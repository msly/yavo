/* Minimal serial TLS 1.2 client memory-BIO probe using installed OpenSSL.
 * Not a production TLS adapter: one bounded exchange, no close_notify loop,
 * resumption, renegotiation, ALPN, TLS policy/configuration or cross-platform ABI. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include <openssl/ssl.h>
#include <openssl/pem.h>
#include <openssl/x509v3.h>

typedef struct { SSL_CTX *ctx; SSL *ssl; } client;
void yavo_native_tls_drop(void *state) {
    client *c = state;
    if (!c) return;
    SSL_free(c->ssl);
    SSL_CTX_free(c->ctx);
    free(c);
}
int32_t yavo_native_tls_open(const uint8_t *in,uint64_t n,void **out) {
    if (n < 4 || n > 65536 || !in[0] || in[0] >= n - 1) return -41;
    unsigned len = in[0];
    char hostname[256];
    for(unsigned i=0;i<len;i++) {
        unsigned char x=in[i+1];
        if (!(x>='a'&&x<='z') && !(x>='0'&&x<='9') && x!='.' && x!='-') return -41;
        hostname[i]=(char)x;
    }
    hostname[len]=0;
    client *c=calloc(1,sizeof *c);
    if (!c) return -42;
    *out=c; /* Every partial state is destroyable by the same group. */
    c->ctx=SSL_CTX_new(TLS_client_method());
    if (!c->ctx) return -42;
    if (!SSL_CTX_set_min_proto_version(c->ctx,TLS1_2_VERSION) ||
        !SSL_CTX_set_max_proto_version(c->ctx,TLS1_2_VERSION)) return -42;
    SSL_CTX_set_verify(c->ctx,SSL_VERIFY_PEER,NULL);
    SSL_CTX_set_options(c->ctx,SSL_OP_NO_RENEGOTIATION | SSL_OP_NO_COMPRESSION);
    BIO *ca=BIO_new_mem_buf(in+1+len,(int)(n-1-len));
    if (!ca) return -42;
    X509 *cert=PEM_read_bio_X509(ca,NULL,NULL,NULL);
    BIO_free(ca);
    if (!cert) return -43;
    int trusted=X509_STORE_add_cert(SSL_CTX_get_cert_store(c->ctx),cert);
    X509_free(cert);
    if (!trusted) return -43;
    c->ssl=SSL_new(c->ctx);
    if (!c->ssl) return -42;
    SSL_set_hostflags(c->ssl,X509_CHECK_FLAG_NEVER_CHECK_SUBJECT);
    if (!SSL_set1_host(c->ssl,hostname) || !SSL_set_tlsext_host_name(c->ssl,hostname)) return -43;
    BIO *reader=BIO_new(BIO_s_mem()), *writer=BIO_new(BIO_s_mem());
    if (!reader || !writer) { BIO_free(reader); BIO_free(writer); return -42; }
    BIO_set_mem_eof_return(reader,-1);
    SSL_set_bio(c->ssl,reader,writer); /* SSL owns both now. */
    SSL_set_connect_state(c->ssl);
    return 0;
}
static int32_t feed(client *c,const uint8_t *p,uint64_t n) {
    if (n>65535 || BIO_ctrl_pending(SSL_get_rbio(c->ssl))>65535-n) return -44;
    if (n && BIO_write(SSL_get_rbio(c->ssl),p,(int)n)!=(int)n) return -44;
    return 0;
}
static int32_t drain(client *c,uint8_t *p,uint64_t cap,uint64_t *actual) {
    size_t pending=BIO_ctrl_pending(SSL_get_wbio(c->ssl));
    if(pending>cap || pending>65535) return -45;
    if(pending && BIO_read(SSL_get_wbio(c->ssl),p,(int)pending)!=(int)pending) return -45;
    *actual=(uint64_t)pending+1;
    return 0;
}
int32_t yavo_native_tls_apply(void *state,const uint8_t *in,uint64_t n,uint8_t *out,uint64_t cap,uint64_t *w) {
    client *c=state;
    if (!c || !c->ssl || !n || cap<1 || cap>65536 || n>65536) return -44;
    if (in[0]==0) {
        if(feed(c,in+1,n-1)) return -44;
        int ret=SSL_do_handshake(c->ssl);
        if(ret==1) {
            X509 *peer=SSL_get1_peer_certificate(c->ssl);
            if(!peer || SSL_get_verify_result(c->ssl)!=X509_V_OK) { X509_free(peer); return -46; }
            X509_free(peer);
            out[0]=1;
        } else {
            int err=SSL_get_error(c->ssl,ret);
            if(err!=SSL_ERROR_WANT_READ && err!=SSL_ERROR_WANT_WRITE) return -46;
            out[0]=0;
        }
        return drain(c,out+1,cap-1,w);
    }
    if(!SSL_is_init_finished(c->ssl) || SSL_get_verify_result(c->ssl)!=X509_V_OK) return -46;
    if(in[0]==1) {
        size_t sent=0;
        if(n<=1 || !SSL_write_ex(c->ssl,in+1,(size_t)(n-1),&sent) || sent!=n-1) return -47;
        out[0]=2;
        return drain(c,out+1,cap-1,w);
    }
    if(in[0]==2) {
        if(feed(c,in+1,n-1)) return -44;
        size_t got=0;
        int ret=SSL_read_ex(c->ssl,out+1,(size_t)(cap-1),&got);
        if(ret==1) { out[0]=3; *w=(uint64_t)got+1; }
        else {
            if(SSL_get_error(c->ssl,ret)!=SSL_ERROR_WANT_READ) return -48;
            out[0]=0; *w=1;
        }
        if(BIO_ctrl_pending(SSL_get_wbio(c->ssl))) return -48;
        return 0;
    }
    return -44;
}
