# YV-D5 loopback-json: Linux x86-64 verification

Inputs (SHA256):

```text
1401c4a9b55addc4604f922055e80823bd4ce2dbc7230498a791cce36e914e16  yavo
7ec52f5bad85f08329e96e219392583a3b0f7f5cbfe906106501560c6f3f7d7f  compiler/runtime/yavo_rt.h
0e7036d74b41890854878ddb36dfc9c6904405df8c292c83ec91d5b5a72f3c6d  examples/loopback-json/main.yv
323f312110f0fcfa619acfdc17e20a6169f9f1f5d1168120f4d12f4f9380d901  examples/loopback-json/check.py
```

* Public imports: `check` passed. Debug and Release with Zig 0.17.1: 12/12
  each. GCC 14.2, ASan/UBSan and allocator accounting: 12/12. The host
  cannot run LeakSanitizer under ptrace; LSan was disabled, not passed.
* 512 full exchanges in one process with a 24-descriptor hard limit,
  each binding a fresh loopback port and checking the decoded greeting.
  This guards against accumulating a descriptor per request; it is not a
  measurement of every allocation or kernel socket state.

Reproduce from the matching checkout with the preinstalled D5 compiler:

```sh
set -eu
D=examples/loopback-json
B=$(mktemp -d)
yavo check "$D/main.yv"
yavo build "$D/main.yv" -o "$B/debug"
yavo build "$D/main.yv" --release -o "$B/release"
python3 -B "$D/check.py" "$B/debug"
python3 -B "$D/check.py" "$B/release"
sanitize() {
  yavo emit-c "$1" -o "$2.c"
  gcc -std=c17 -pthread -O1 -g -fno-omit-frame-pointer -fno-pie -no-pie \
    -fsanitize=address,undefined -DYV_ALLOC_CHECK -Icompiler/runtime "$2.c" -o "$2" -lm
}
export YAVO_ALLOC_CHECK=1 ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1
sanitize "$D/main.yv" "$B/san"
python3 -B "$D/check.py" "$B/san"

# Keep fetch, serve and the JSON response unchanged. Replace only the test entry.
sed '/^fn main() {/,$d' "$D/main.yv" > "$B/repeat.yv"
cat >> "$B/repeat.yv" <<'YV'
fn main() {
    for i in 0..512 {
        let response = fetch() catch e { panic("fetch failure") }
        assert(response.status == 200)
        let fields: Vec[String] = ["message".toString()]
        let spans = json.selectObject(response.body, fields, 8) catch e { panic("bad object") }
        let span = spans[0]
        let text = json.decodeString(response.body[span.start..span.end]) catch e { panic("bad string") }
        assert(text == "你好，\"Yavo\" 👋")
    }
    println("512")
}
YV
sanitize "$B/repeat.yv" "$B/repeat"
prlimit --nofile=24:24 -- "$B/repeat"   # stdout: 512
```

Additional scratch-only checks under the same sanitizers and descriptor
limit all exited 1 with empty stdout. Each started from the original source:

* Request `/v1/missing` instead of `/v1/info`: HTTP 404.
* Serve `{"name":"Yavo","features":[1,]}` and select `name`: JSON error at
  byte 29, even though the invalid array was not selected.
* Use a 100 ms budget and request `/bad path`: InvalidTarget. The server
  times out and the scope joins. Repeating this with an extra successful
  `try http.close(listener)` directly before the cleanup close still reports
  InvalidTarget, not the secondary Closed error.
