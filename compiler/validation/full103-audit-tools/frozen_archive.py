"""Independently validate the members of one frozen semantic-suite artifact."""
from collections import Counter
import base64
import hashlib
import json
from pathlib import PurePosixPath
import re
import subprocess
import tarfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git_inputs(head):
    process = subprocess.Popen(["git", "archive", head, "selfhost", "tools/ci/validation-policy.json",
                                "compiler/runtime/yavo_rt.h", "compiler/toolchain.lock"], stdout=subprocess.PIPE)
    result = {}
    with process.stdout, tarfile.open(fileobj=process.stdout, mode="r|") as archive:
        for member in archive:
            if member.isfile():
                result[member.name] = archive.extractfile(member).read()
    assert process.wait() == 0
    return result


def normalized(value):
    return str(value).replace("\\", "/")


def index_digest(rows):
    return sha(json.dumps(sorted(rows), separators=(",", ":"), ensure_ascii=True).encode())


PRIMARY = re.compile(rb"[^\r\n]+?:([1-9][0-9]*):([1-9][0-9]*): ([EU][0-9]{4}): ([^\r\n]+)\r?\n?")
PANIC = re.compile(rb"^yavo panic \[(P-[A-Z-]+)\]", re.M)
SENTINEL = b"existing output must survive a rejected input\n"
FLAGS = {
    "debug": ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O0", "-g"],
    "release": ["-std=c17", "-fno-strict-aliasing", "-DYV_ALLOC_CHECK", "-O2", "-s"],
}


def qualify(archive, members, head, label):
    errors = []
    issue_count = 0
    def check(condition, cause):
        nonlocal issue_count
        if not condition:
            issue_count += 1
            if len(errors) < 50:
                errors.append(cause)
    def receipt(name):
        return json.loads(archive.read(name))

    bootstrap = receipt("selfhost/receipt.json")
    before = receipt("core-environment-before.json")
    after = receipt("core-environment-after.json")
    check(bootstrap["status"] == "passed" and bootstrap["self_hosted"] is True and
          bootstrap["achieved"] == "self-hosted-fixed-point", "successful compiler fixed point")
    check(bootstrap["validation_tier"] == "full-fixtures" and
          bootstrap["reference_mode"] == "frozen-fixtures" and "case_selection" not in bootstrap and
          "stage0" not in bootstrap["inputs"], "tier/reference identity")
    checks = {row["id"]: row for row in bootstrap["checks"]}
    check(len(checks) == len(bootstrap["checks"]) and bootstrap["checks_failed"] == 0 and
          sum(row["passed"] is True for row in checks.values()) == bootstrap["checks_passed"], "checks inventory")
    for name in ("self_compilation_fixed_point", "stage3_binary_reproduces_stage2", "inputs_unchanged_during_run",
                 "seed_compiler", "lexer_units", "lexer_units_selfhost"):
        check(checks[name]["passed"] is True, "missing " + name)
    check(all("application" not in name and "sanitize" not in name for name in bootstrap["inputs"]), "scope")

    for env, phase in ((before,"before"),(after,"after")):
        check(env["phase"] == phase and env["stage0_source_tree_present"] is False and
              set(env["command_lookup"]) == {"cargo","rustc","rustup","yavo"} and
              all(v is None for v in env["command_lookup"].values()) and len(env["stage0_paths_checked"]) >= 4,
              "source-free environment " + phase)
    boot_hash = members["selfhost/receipt.json"][0]
    check(after.get("receipt_sha256") == boot_hash, "after binds bootstrap")
    archive_paths = set(members)
    inputs = bootstrap["inputs"]
    seed_c = normalized(inputs["seed"]["path"])
    root = seed_c.rsplit("/selfhost/seed/", 1)[0]
    runner_work = normalized(bootstrap["work"])
    prefix = "selfhost/" + runner_work.rsplit("/", 1)[-1] + "/"
    stage1 = normalized(inputs["subset_compiler"]["path"])
    exe = ".exe" if stage1.endswith(".exe") else ""
    stage2 = runner_work + "/stages/stage2/yavo-selfhost" + exe
    zig = normalized(inputs["zig"]["path"])
    git = git_inputs(head)
    manifest_raw = git["selfhost/tests/cases.json"]
    manifest = json.loads(manifest_raw)["cases"]
    expected = {c["id"]:c for c in manifest}
    rows = {r["id"]:r for r in bootstrap["cases"]}
    kcounts = Counter(c["kind"] for c in manifest)
    check(set(rows) == set(expected) and len(bootstrap["cases"]) == len(manifest) == len(rows) == 2241,
          "entire manifest exact, unique")
    check(bootstrap["total"] == bootstrap["passed"] == len(rows) and bootstrap["failed"] == 0 and
          bootstrap["case_counts"] == kcounts, "bootstrap case totals")
    check(not inputs["seed_compiler"]["external"] and inputs["seed"]["sha256"] == sha(git["selfhost/seed/yavo-selfhost.c"]),
          "actual committed seed")
    for key, path in {"manifest_sha256":"selfhost/tests/cases.json","harness_sha256":"selfhost/bootstrap.py",
                      "runtime_sha256":"compiler/runtime/yavo_rt.h","toolchain_lock_sha256":"compiler/toolchain.lock",
                      "validation_policy_sha256":"tools/ci/validation-policy.json"}.items():
        check(inputs[key] == sha(git[path]), "exact revision " + key)
    for key, base in (("fixtures","selfhost/tests/"),("fixture_modules","selfhost/tests/"),("examples","selfhost/examples/"),
                      ("source_prefixes","selfhost/"),("yavo_sources","")):
        for name, digest in inputs[key].items():
            check(sha(git[base + normalized(name)]) == digest, "input bytes " + name)
    fixture_names = {case["file"] for case in manifest}
    expected_modules = {path.removeprefix("selfhost/tests/") for path in git
                        if path.startswith("selfhost/tests/") and path.endswith(".yv")} - fixture_names
    check(set(normalized(x) for x in inputs["fixture_modules"]) == expected_modules, "full helper input set")
    check(set(inputs["fixtures"]) == fixture_names, "complete fixture source identities")
    for stage in ("stage2", "stage3"):
        cdata = bootstrap["stages"][stage + "_c"]
        check(members[prefix + "stages/" + stage + "/yavo-selfhost.c"] == (cdata["sha256"],cdata["bytes"]),
              "archived compiler C " + stage)
        check(members[prefix + "stages/" + stage + "/yavo-selfhost" + exe][0] == bootstrap["stages"][stage+"_sha256"],
              "archived binary " + stage)
    check(members[prefix+"yavo-selfhost"+exe][0] == inputs["subset_compiler"]["sha256"] and
          inputs["seed_compiler"]["compiler"]["sha256"] == members[prefix+"seed/yavo-selfhost"+exe][0],
          "archived stage1 and seed compiler")
    check(bootstrap["stages"]["stage2_c"] == bootstrap["stages"]["stage3_c"] and
          bootstrap["stages"]["stage2_sha256"] == bootstrap["stages"]["stage3_sha256"], "compiler fixed point")
    def stream(cmd, key):
        data = base64.b64decode(cmd[key]["base64"],validate=True)
        check((sha(data), len(data)) == (cmd[key]["sha256"], cmd[key]["bytes"]), "command " + key + " raw byte integrity")
        return data
    def raw_file(cmd, label):
        member = prefix+"commands/"+label+"/"
        check(json.loads(archive.read(member+"command.json")) == cmd, label+" exact raw command JSON")
        check(cmd["environment"].get("YAVO_ALLOC_CHECK") == "1" and cmd["environment"].get("YAVO_NO_CACHE") == "1", label+" allocation/cache environment")
        for key in ("stdout","stderr"):
            check(members[member+key] == (cmd[key]["sha256"],cmd[key]["bytes"]),label+" archived "+key)
        payload = json.dumps(cmd, ensure_ascii=False, indent=2, sort_keys=True)+"\n"
        possible = [(sha(raw),len(raw)) for raw in (payload.encode(),payload.replace("\n","\r\n").encode())]
        check(members[member+"command.json"] in possible,label+" archived command record")
    def command(cmd, args, rc, context):
        check([normalized(x) for x in cmd["argv"]] == args and cmd["timed_out"] is False and cmd["exit_code"] == rc, context)
        return stream(cmd,"stdout"),stream(cmd,"stderr")
    def diagnostic(case, out, err, ident):
        primary = PRIMARY.fullmatch(err)
        check(not out and primary is not None and primary[3].decode() == case["diagnostic"] and
              ("diagnostic_at" not in case or [int(primary[1]),int(primary[2])] == case["diagnostic_at"]) and
              case.get("message","").encode() in primary[4], ident + " primary diagnostic")
    counts = Counter()
    source_index, c_index, bin_index, diagnostic_index = [],[],[],[]
    for ident in sorted(rows):
        case,row = expected[ident],rows[ident]
        source_bytes = git["selfhost/tests/"+case["file"]]
        rdir, archive_dir = runner_work+"/programs/"+ident+"/",prefix+"programs/"+ident+"/"
        source = root+"/selfhost/tests/"+case["file"]
        if "source_prefix" in case:
            original = git["selfhost/"+case["source_prefix"]]
            source_bytes = original + source_bytes
            source = rdir+"input.yv"
            check(members[archive_dir+"input.yv"] == (sha(source_bytes),len(source_bytes)), ident + " assembled member")
        accepted = case["kind"] in ("run","panic")
        check(row["passed"] is True and row["kind"]==case["kind"] and row["file"]==case["file"] and
              row["source_sha256"]==sha(source_bytes) and "reference_check" not in row, ident+" fixture identity")
        source_index.append([ident,row["kind"],sha(source_bytes)])
        first_check = None
        for phase,key,compiler in (("stage1","subset_check",stage1),("stage2","stage2_check",stage2)):
            raw_file(row[key],ident+("-subset-check" if phase=="stage1" else "-stage2-check"))
            out,err = command(row[key], [compiler,"check",source], 0 if accepted else 1, ident+" check "+phase)
            if accepted: check(not out and not err, ident+" accepted check")
            else: diagnostic(case,out,err,ident)
            if first_check is None: first_check = (out,err)
            else: check(first_check==(out,err), ident+" dual check byte agreement")
            counts["frontend_checks"]+=1
        if not accepted:
            diagnostic_index.append([ident,case["diagnostic"],case.get("diagnostic_at"),sha(first_check[1])])
            for phase,pfx,compiler,holder in (("stage1","",stage1,row),("stage2","stage2-",stage2,row["stage2_rejection"])):
                check(holder["no_output_created"] and holder["existing_output_preserved"], ident+" file guard "+phase)
                for key,fname in (("emit_rejected_new",pfx+"rejected-new.c"),("emit_rejected_existing",pfx+"rejected.c")):
                    raw_file(holder[key],ident+("-stage2" if phase=="stage2" else "")+"-reject-"+("new" if key.endswith("new") else "existing"))
                    out,err=command(holder[key],[compiler,"emit-c",source,"-o",rdir+fname],1,ident+" "+key+" "+phase)
                    diagnostic(case,out,err,ident)
                    if key.endswith("new"):check(archive_dir+fname not in archive_paths, ident+" unexpected new file")
                    else:check(members[archive_dir+fname]==(sha(SENTINEL),len(SENTINEL)),ident+" sentinel bytes")
                    counts["rejected_exports"]+=1
            continue
        hashes=[]
        for command_key,digest_key,fname,compiler in (("emit","generated_c_sha256","program.c",stage1),
                ("emit_repeat","repeat_c_sha256","repeat.c",stage1),("stage2_emit","stage2_c_sha256","stage2.c",stage2)):
            raw_file(row[command_key],ident+{"emit":"-emit","emit_repeat":"-emit-repeat","stage2_emit":"-stage2-emit"}[command_key])
            command(row[command_key],[compiler,"emit-c",source,"-o",rdir+fname],0,ident+" "+command_key)
            actual,size=members[archive_dir+fname]
            check(size>0 and actual==row[digest_key], ident+" compiled C member "+fname)
            hashes.append(actual)
            counts["accepted_exports"]+=1
        check(len(set(hashes))==1 and row["deterministic_c"],ident+" three byte-identical C outputs")
        c_index.append([ident,hashes[0]])
        check(sorted(m["mode"] for m in row["modes"])==["debug","release"],ident+" build profiles")
        for mode in row["modes"]:
            key=mode["mode"]; leaf="candidate-"+key+exe;binary=rdir+leaf
            check(mode["passed"] and "reference_run" not in mode and "reference_build" not in mode,ident+" candidate-only")
            raw_file(mode["candidate_build"],ident+"-"+key+"-candidate-build")
            raw_file(mode["candidate_run"],ident+"-"+key+"-candidate-run")
            command(mode["candidate_build"],[zig,"cc",*FLAGS[key],"-I",root+"/compiler/runtime",rdir+"program.c","-o",binary],0,ident+" "+key+" build")
            run=mode["candidate_run"]
            is_panic=case["kind"]=="panic"
            out,err=command(run,[binary],101 if is_panic else 0,ident+" "+key+" execute")
            check(out==case["stdout"].encode(),ident+" stdout")
            if is_panic:
                match=PANIC.search(err)
                check(match is not None and match[1].decode()==case["panic"],ident+" panic")
            else: check(err==case.get("stderr","").encode(),ident+" stderr")
            if case.get("isolated_cwd"):
                check(normalized(run["cwd"])==rdir+"candidate-"+key+"-cwd",ident+" isolated cwd")
            else: check(normalized(run["cwd"])==root,ident+" fixture cwd")
            check(run.get("fixture_environment")==case.get("environment"),ident+" fixture environment")
            actual,size=members[archive_dir+leaf]
            check(actual==mode["candidate_sha256"] and size>0,ident+" archived program")
            bin_index.append([ident,key,actual,size]);counts["native_executions"]+=1
    check(counts=={"frontend_checks":4482,"accepted_exports":2880,"rejected_exports":5124,"native_executions":1920},"execution totals")
    verifier=receipt("selfhost/full-fixtures-verification.json")
    check(verifier["status"]=="passed" and verifier["bootstrap_receipt_sha256"]==boot_hash and
          verifier["manifest_sha256"]==sha(manifest_raw), "attested complete producer")
    guide=receipt("selfhost-agent-docs/receipt.json")
    guide_src=subprocess.check_output(["git","show",head+":tools/ci/agent-doc-cases.json"])
    guide_text=subprocess.check_output(["git","show",head+":docs/agent-start.md"])
    guide_specs={c["id"]:c for c in json.loads(guide_src)}
    check(guide["bootstrap"]["receipt_sha256"]==boot_hash and guide["total"]==guide["passed"]==24 and
          guide["guide_sha256"]==sha(guide_text) and guide["cases_sha256"]==sha(guide_src),"bound live guide consumer")
    guide_summary={}
    for stage,binary_hash in (("stage1",inputs["subset_compiler"]["sha256"]),("stage2",bootstrap["stages"]["stage2_sha256"])):
        member="selfhost-agent-docs/"+stage+"/receipt.json"
        g=receipt(member)
        chk_stage=guide["producers"][stage]
        check(chk_stage["receipt_sha256"]==members[member][0] and chk_stage["sha256"]==binary_hash==g["compiler_sha256"],
              "guide producer hash "+stage)
        check({row["id"] for row in g["results"]}==set(guide_specs) and g["total"]==g["passed"]==12, "guide inventory")
        for row in g["results"]:
            spec=guide_specs[row["id"]]
            if "error" in spec:
                cm=row["check"]
                ds=json.loads(stream(cm,"stdout"))
                prim=next(x for x in ds["diagnostics"] if x["severity"]=="ERROR")
                check(cm["exit_code"]==1 and not cm["timed_out"] and stream(cm,"stderr")==b"" and
                      prim["code"]==spec["error"] and ds["source_sha256"]==row["source_sha256"],"guide primary")
                if row["id"]=="rhs_borrow": check([prim["code"],prim["primary"]["line"],prim["primary"]["column"]]==["E0102",8,18],"guide RHS")
            else:
                cm=row["run"]
                check(row["build"]["exit_code"]==0 and not row["build"]["timed_out"] and cm["exit_code"]==0 and not cm["timed_out"] and
                      stream(cm,"stdout")==spec["stdout"].encode() and not stream(cm,"stderr"),"guide executable")
        guide_summary[stage]={"passed":g["passed"],"total":g["total"],"rhs_borrow":{"code":"E0102","line":8,"column":18},"receipt_sha256":members[member][0]}
    return {"verified":not errors,"problems":errors,"issue_count":issue_count,"full_fixtures":{
        "platform":label,"bootstrap_sha256":boot_hash,"mode":bootstrap["reference_mode"],"tier":bootstrap["validation_tier"],
        "cases":len(rows),"by_kind":dict(kcounts),"checks":{k:v["status"] for k,v in checks.items()},
        "stage1_binary":inputs["subset_compiler"]["sha256"],"stage2_binary":bootstrap["stages"]["stage2_sha256"],
        "stage3_binary":bootstrap["stages"]["stage3_sha256"],"stage2_c":bootstrap["stages"]["stage2_c"],
        "stage3_c":bootstrap["stages"]["stage3_c"],"committed_seed_sha256":inputs["seed"]["sha256"],
        "manifest_sha256":sha(manifest_raw),"source_index_sha256":index_digest(source_index),
        "generated_c_index_sha256":index_digest(c_index),"binary_index_sha256":index_digest(bin_index),
        "diagnostic_bytes_index_sha256":index_digest(diagnostic_index),"counts":dict(counts),
        "before":before,"after":after,"verifier":verifier,"guide":guide_summary,
        "verifier_sha256":members["selfhost/full-fixtures-verification.json"][0]}}
