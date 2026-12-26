#!/usr/bin/env python3
"""Real locked-Zig/OpenSSL memory-BIO client, only self-owned IPv4 loopback."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import threading

HERE=Path(__file__).resolve().parent
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("compiler","zig","work","ssl-archive","crypto-archive","zstd-archive","zlib-archive","include","arch-include"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument('--sanitized-binary',type=Path,help='independently checked/generated and sanitized ELF; skips native-build in this separate profile')
    a=p.parse_args();work=a.work.resolve();work.mkdir();(work/"tmp").mkdir()
    for name in ("tls.yv","tls_client.c"): shutil.copyfile(HERE/name,work/name)
    archives={"libssl.a":a.ssl_archive,"libcrypto.a":a.crypto_archive,"libzstd.a":a.zstd_archive,"libz.a":a.zlib_archive}
    for name, path in archives.items(): shutil.copyfile(path,work/name)
    zig=a.zig.resolve();compiler=a.compiler.resolve()
    env=dict(os.environ,YAVO_HOME=str(zig.parent.parent.parent),TMPDIR=str(work/"tmp"),TEMP=str(work/"tmp"),TMP=str(work/"tmp"),YAVO_NO_CACHE="1")
    env.pop("YAVO_CC",None)
    for key in ("SSL_CERT_FILE","SSL_CERT_DIR","OPENSSL_CONF","OPENSSL_MODULES","OPENSSL_ENGINES"):
        env.pop(key,None)
    env.setdefault("ZIG_LOCAL_CACHE_DIR",str(work/"zig-local"))
    env.setdefault("ZIG_GLOBAL_CACHE_DIR",str(work/"zig-global"))
    rows=[]; cases=[]; report={"compiler":sha(compiler),"zig":sha(zig),"archives":{n:sha(work/n) for n in archives},
                                "rows":rows,"cases":cases,"passed":False}
    def save(): (work/"receipt.json").write_text(json.dumps(report,indent=2)+"\n")
    def run(label,argv,code=0,stdout=None):
        command=list(map(str,argv))
        r=subprocess.run(command,env=env,cwd=work,capture_output=True,timeout=90)
        success=r.returncode==code and (stdout is None or r.stdout==stdout)
        rows.append({"label":label,"argv":command,"exit":r.returncode,"stdout":r.stdout.decode(errors="replace"),
                     "stderr":r.stderr.decode(errors="replace"),"pass":success})
        save()
        if not success: raise AssertionError((label,r.returncode,r.stderr[:1000]))
        return r
    run("openssl-version",["openssl","version"])
    if a.sanitized_binary:
        report["profile"]="independent generated-C sanitizer executable (not native-build)"
        shutil.copyfile(a.sanitized_binary.resolve(),work/"client")
        (work/"client").chmod(0o700)
    else:
        report["profile"]="locked native-build"
        run("compile-shim",[zig,"cc","-O2","-I",a.include.resolve(),"-I",a.arch_include.resolve(),"-c","tls_client.c","-o","tls.o"])
        base=[compiler,"native-build","tls.yv","-o","client","--resource","yavo_native_tls","--object","tls.o"]
        # Debian OpenSSL with zlib/zstd requires its explicit locally installed
        # dependencies. Preserve the actual negative link (no fallback), then link.
        run("missing-compression-dependencies",[*base,"--object","libssl.a","--object","libcrypto.a"],code=4)
        assert not (work/"client").exists()
        run("build-native-tls",[*base,*sum((["--object",n] for n in archives),[])])
    report["binary_sha256"]=sha(work/"client");save()
    for name in ("good","wrong"):
        run("create-"+name+"-ca",["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
             "-subj","/CN=Yavo local fixture "+name+" CA","-addext","basicConstraints=critical,CA:TRUE",
             "-addext","keyUsage=critical,keyCertSign,cRLSign","-keyout",name+".key","-out",name+".pem"])
    run("create-origin-csr",["openssl","req","-new","-newkey","rsa:2048","-nodes",
        "-subj","/CN=unused-cn.test","-keyout","server.key","-out","server.csr"])
    (work/"ext").write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost.test\n")
    run("sign-origin",["openssl","x509","-req","-in","server.csr","-CA","good.pem","-CAkey","good.key",
                      "-CAcreateserial","-days","1","-extfile","ext","-out","server.pem"])
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ctx.maximum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(work/"server.pem",work/"server.key")
    sni=[]
    ctx.set_servername_callback(lambda _sock,name,_ctx:sni.append(name))
    for label, host, ca, expected in (("verified","localhost.test","good.pem",0),
                                       ("wrong-ca","localhost.test","wrong.pem",5),
                                       ("wrong-san","wrong.test","good.pem",5),
                                       ("cn-only-mismatch","unused-cn.test","good.pem",5),
                                       ("verified-after-failures","localhost.test","good.pem",0)):
        state={"received":[],"handshake":False}
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1",0));listener.listen(1);listener.settimeout(8)
            def server():
                try:
                    conn,peer=listener.accept()
                    with conn:
                        conn.settimeout(8)
                        with ctx.wrap_socket(conn,server_side=True) as secure:
                            state["handshake"]=True;state["version"]=secure.version()
                            data=b""
                            while len(data)<6:
                                block=secure.recv(6-len(data))
                                if not block:break
                                data+=block
                            state["received"]=list(data)
                            if data==b"ping\0\xff":secure.sendall(b"pong\0\xff")
                except (OSError,ssl.SSLError) as e:
                    state["error"]=type(e).__name__
            thread=threading.Thread(target=server)
            thread.start()
            r=run(label,[work/"client",str(listener.getsockname()[1]),host,ca],code=expected)
            thread.join(10);assert not thread.is_alive()
        if expected==0:
            assert r.stdout==b"verified TLS ciphertext and binary echo\n"
            assert state["handshake"] and state["version"]=="TLSv1.2" and state["received"]==list(b"ping\0\xff")
        else:
            assert r.stdout==b"handshake error -46\n" and not state["handshake"] and state["received"]==[]
        assert sni[-1]==host
        cases.append({"case":label,"exit":r.returncode,"server":state,"hostname":host,"fixture_ca":ca})
        save()
    # A malformed CA must fail construction before even connecting to a peer.
    (work/"bad-ca.pem").write_text("not a certificate\n")
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1",0));listener.listen(1);listener.settimeout(0.2)
        run("malformed-ca-before-connect",[work/"client",str(listener.getsockname()[1]),"localhost.test","bad-ca.pem"],
            code=3,stdout=b"open error -43\n")
        try: listener.accept()
        except TimeoutError: pass
        else: raise AssertionError("failure reached peer")
    cases.append({"case":"malformed-ca-before-connect","exit":3,"accepted":False})
    report.update(passed=True,external_connections=False,certificate_validation="explicit CA and DNS SAN, no CN fallback")
    save()
    print(json.dumps({"passed":True,"cases":len(cases),"commands":len(rows)}))
if __name__=="__main__":main()
