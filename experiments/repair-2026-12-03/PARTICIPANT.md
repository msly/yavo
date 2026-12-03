# Participant instructions

Complete T01–T12 in order, using only Yavo and its standard library. This is one independent session. Implement each task as an executable reading standard input and writing the specified standard output. The entry file is `main.yv`. Keep T04's required parsing logic in a separate source module and implement T06's required three worker threads. All other structure is up to you.

Use only the `lab.pl` interface described below. Do not inspect the repository, the compiler implementation, hidden cases, other runs, previous experiments, or the runner source. Do not ask other agents for help or delegate. Do not use network resources, external dependencies, other compilers, or alternative ways to read, write or execute files. No infrastructure or language changes are permitted during the session. The only tool you may use for the lab is the remote command tool (`mcp__mcp-3__exec_command`, load its schema with ToolSearch `select:mcp__mcp-3__exec_command` if needed); do not use any other tool for the work.

Every remote tool request must invoke exactly one allowed lab operation. Do not combine several operations or shell commands in a request. Use the observed output rather than guessing whether a command succeeded. If a remote command is still running, wait for it with the tool's own continuation interface and mention that extra poll in your final message; do not start a competing lab operation.

The runner path is `experiments/repair-2026-12-03/tools/lab.pl`, run from the remote working directory `/data1/workspace/github/workspace/yavo`. Replace `RUN` with your assigned ID. Available commands:

```
perl experiments/repair-2026-12-03/tools/lab.pl RUN doc instructions
perl experiments/repair-2026-12-03/tools/lab.pl RUN doc tasks
perl experiments/repair-2026-12-03/tools/lab.pl RUN doc T01
perl experiments/repair-2026-12-03/tools/lab.pl RUN doc cheatsheet
perl experiments/repair-2026-12-03/tools/lab.pl RUN doc cheatsheet 1 180
perl experiments/repair-2026-12-03/tools/lab.pl RUN write T01 main.yv
perl experiments/repair-2026-12-03/tools/lab.pl RUN read T01 main.yv
perl experiments/repair-2026-12-03/tools/lab.pl RUN build T01
perl experiments/repair-2026-12-03/tools/lab.pl RUN public T01
perl experiments/repair-2026-12-03/tools/lab.pl RUN run T01
perl experiments/repair-2026-12-03/tools/lab.pl RUN submit T01
perl experiments/repair-2026-12-03/tools/lab.pl RUN seal
```

`doc T01` through `doc T12` return individual task specifications and examples. You may read the full task list instead, but use per-task documents if the tool truncates output. `doc cheatsheet` is the Yavo language reference. The frozen sheet has 513 lines; read it in ranges 1–180, 181–360 and 361–513 to avoid output truncation. Optional inclusive START END line numbers work on every document. `write` reads the entire file from standard input; use a single quoted here-document to pass source bytes without shell interpolation. The filename is `main.yv`; module names may contain ASCII letters, digits, underscores, hyphens and slash-separated subdirectories, always with the `.yv` extension. The runner saves every file write and takes a complete immutable snapshot before each build. `read` only reads your own source.

`build` uses the fixed compiler and flags, preserves its command and diagnostics, and consumes one of eight build attempts available per task. There is no `check` operation and no way to alter build flags. `public` executes the two public examples and reports exact expected and observed output. `run` accepts your own test input on stdin and reports its output; it does not reveal hidden cases. Use `public` at least once after a successful build before submitting. You may repair code in response to visible diagnostics or public/custom tests, within the eight-build limit. If a task remains unsuccessful, submit its current source and continue; do not conceal the failure. A compiler diagnostic that says a construct is outside the compiler's current subset means that this compiler does not accept it yet: rewrite the program without it if you can, and otherwise submit your best attempt.

`submit Txx` permanently freezes that task's final source. Complete the next task without revisiting earlier submissions. After all twelve submissions, call `seal`, then give a short final message stating completion, any unsolved tasks, and any remote-session polling or protocol deviations. Do not estimate tokens or reconstruct timing; the controller records the observable quantities.

Work independently. Hidden tests are run only after all sessions have submitted, and their results are not available for repair.
