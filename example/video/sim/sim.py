#===================================================================================================
#
#   Project : Video Verification Platform
#
#   Description
#       QuestaSim UVM simulation flow: init, compile, optimize, run, coverage, Visualizer, clean.
#       Replaces the Makefile; same tool invocations, same generated reload.do.
#
#   Additional info
#       Subcommands map one-to-one onto the former make targets; options replace the make
#       variables (--test, --seed, --debug, --cov, --on-stop, --sim-time, extra tool args).
#       Exit code is the verdict: a run fails on any UVM_ERROR/UVM_FATAL, on a simulator error
#       outside UVM, or when it never reached the UVM report summary. --allow-uvm-errors names
#       the report IDs a fault-injection test must raise errors under.
#
#   Author  : TBD9rain
#
#===================================================================================================


"""QuestaSim UVM simulation driver for the video verification platform."""

import argparse
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

#  ---------------------------------------------------------------------------
#  Project configuration
#  ---------------------------------------------------------------------------

TB_MODULE = "video_tb"
SRC_FILELIST = "src_filelist.txt"
TB_FILELIST = "tb_file_list.txt"
SIM_LOG = "sim.log"
OPT_DESIGN = "opt_tb"

DEFAULT_TEST = "VideoBaseTest"
DEFAULT_QUESTA_HOME = "D:/questasim64_2026.2"

#  Vendor simulation library searched for modules the RTL leaves undefined; empty
#  disables the search. Lattice PMI lives at, for example,
#    Diamond: D:/lscc/diamond/3.11_x64/cae_library/simulation/verilog/pmi
#    Radiant: D:/lscc/radiant/3.2/ip/pmi0
DEFAULT_PMI_LIB = ""

UVM_VERSION = "uvm-1.2"
SUPPRESS = "223"

#  Regression: the test list, and the UVM global timeout every regression run gets so
#  a hung test fails instead of stalling the whole regression. Give it with a unit;
#  it is converted to SIM_RESOLUTION steps, which is what +UVM_TIMEOUT counts in.
#  Size it well above the longest test.
REGRESS_LIST = "regress.txt"
REGRESS_UVM_TIMEOUT = "1ms"
SIM_RESOLUTION = "1ps"
STAGES = ("smoke", "check", "cov")

LOG_DIR = "logs"
COV_DIR = "cov"

CLEAN_DIRS = ["work", ".visualizer", "cov_rpt_html", LOG_DIR, COV_DIR, "__pycache__"]
CLEAN_FILES = [
    "modelsim.ini", "questa.ini", "design.bin", SIM_LOG, "qwave.db", "reload.do",
    "sum.ucdb", "transcript", "visualizer.log", "tr_db.log", "sysinfo.log",
]

SIM_DIR = Path(__file__).resolve().parent


#  ---------------------------------------------------------------------------
#  Command helpers
#  ---------------------------------------------------------------------------

def tool_path(name):
    """Resolve a tool on PATH. Windows CreateProcess does not apply PATHEXT itself."""
    resolved = shutil.which(name)
    if resolved is None:
        sys.exit(f"[sim.py] {name} is not on PATH; check the QuestaSim installation")
    return resolved


def run_tool(label, argv, check=True, no_stdin=False, quiet=False):
    """Run one tool, echoing the command the way the Makefile echoed its target."""
    if not quiet:
        print(f"[sim.py: {label}] {' '.join(argv)}", flush=True)
    #  A batch vsim drops to its prompt on $stop; without a stdin it reads EOF there
    #  and quits, instead of waiting for a console that a script run does not have.
    stdin = subprocess.DEVNULL if no_stdin else None
    out = subprocess.DEVNULL if quiet else None
    result = subprocess.run([tool_path(argv[0])] + argv[1:], cwd=SIM_DIR, stdin=stdin,
                            stdout=out, stderr=out)
    if check and result.returncode != 0:
        sys.exit(f"[sim.py: {label}] failed with exit code {result.returncode}")
    return result.returncode


def uvm_paths(questa_home):
    home = questa_home.rstrip("/")
    return {
        "lib": f"{home}/{UVM_VERSION}",
        "src": f"{home}/verilog_src/{UVM_VERSION}/src",
        "dpi": f"{home}/{UVM_VERSION}/win64/uvm_dpi",
    }


def vlog_cover_args(args):
    return ["+cover=bcefst"] if args.cov else []


def vopt_debug_args(args):
    if args.debug == 2:
        return ["-designfile", "design.bin", "-debug,livesim"]
    if args.debug == 1:
        return ["-debug"]
    return []


def vsim_debug_args(args):
    if args.debug == 2:
        return ["-visualizer", "-qwavedb=+livesim", "-classdebug"]
    if args.debug == 1:
        return ["-c", "-qwavedb=+signal"]
    return ["-c"]


def vlog_src_argv(args):
    argv = ["vlog", "-work", "work", "-suppress", SUPPRESS] + vlog_cover_args(args)
    if args.pmi_lib:
        argv += ["+libext+.v", "-y", args.pmi_lib]
    return argv + ["-f", SRC_FILELIST]


def vlog_tb_argv(args):
    paths = uvm_paths(args.questa_home)
    return [
        "vlog", "-work", "work", "-suppress", SUPPRESS, "-sv", "-sv17compat",
        f"+incdir+{paths['src']}", "-L", UVM_VERSION, "-f", TB_FILELIST,
    ]


def vopt_argv(args):
    return [
        "vopt", "-64", "-O4", "-suppress", "223,2240,53",
    ] + vopt_debug_args(args) + args.vopt_args + [
        "-L", UVM_VERSION, TB_MODULE, "-o", OPT_DESIGN,
    ]


def vsim_base_argv(args):
    paths = uvm_paths(args.questa_home)
    argv = vsim_debug_args(args) + [
        "-lib", "work", "-L", UVM_VERSION, "-sv_lib", paths["dpi"],
    ]
    if args.cov:
        argv += ["-coverage"]
    argv += [
        f"+UVM_TESTNAME={args.test}",
        "-sv_seed", str(args.seed),
        "-onfinish", args.on_stop,
    ]
    if args.uvm_timeout:
        #  ",NO": a test's own set_timeout() cannot lift it
        argv += [f"+UVM_TIMEOUT={sim_steps(args.uvm_timeout)},NO"]
    argv += args.vsim_args + [
        "-suppress", SUPPRESS, OPT_DESIGN, "-t", SIM_RESOLUTION, "-l", args.log,
    ]
    return argv


TIME_UNITS = {"fs": 1e-15, "ps": 1e-12, "ns": 1e-9, "us": 1e-6, "ms": 1e-3, "s": 1.0}


def sim_steps(value):
    """'1ms' -> simulator steps at SIM_RESOLUTION; a bare number is taken as steps."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-z]*)\s*", value)
    r = re.fullmatch(r"(\d+)([a-z]+)", SIM_RESOLUTION)
    if not m or (m.group(2) and m.group(2) not in TIME_UNITS):
        sys.exit(f"[sim.py] cannot read time value {value!r}; use e.g. 500us or 2ms")
    if not m.group(2):
        return m.group(1)
    step = int(r.group(1)) * TIME_UNITS[r.group(2)]
    return str(round(float(m.group(1)) * TIME_UNITS[m.group(2)] / step))


def run_name(args):
    """Test and seed: names the run's log and coverage file, so runs never collide."""
    return f"{args.test}_{args.seed}"


def cov_file(args):
    return f"{COV_DIR}/{run_name(args)}.ucdb"


def run_do_script(args, until_end):
    """Tcl fed to vsim -do, matching the Makefile's RUN_ALL_DO / RUN_TIME_DO."""
    lines = ["set UserTimeUnit ns;"]
    if args.cov:
        #  -onexit: saved on $stop, $finish and on the EOF quit alike
        lines.append(f"coverage save -onexit {cov_file(args)};")
    if args.debug == 2:
        lines.append("if {[file exists wave.do]} {do wave.do};")
    if until_end:
        lines += ["run -all;", "simstats;"]
    else:
        lines += ["set RunLength 1000;", f"run {args.sim_time};"]
    return " ".join(lines)


#  ---------------------------------------------------------------------------
#  UVM log inspection
#  ---------------------------------------------------------------------------

SUMMARY_RE = re.compile(r"^(UVM_ERROR|UVM_FATAL)\s*:\s*(\d+)\s*$")
MESSAGE_RE = re.compile(r"\b(UVM_ERROR|UVM_FATAL)\b")
#  printed once the UVM phases are over, by a normal end and by a UVM_FATAL alike
FINISHED_RE = re.compile(r"^--- UVM Report Summary ---")
#  raised outside UVM: $error, $fatal, a failed assertion, a design that did not load
TOOL_ERROR_RE = re.compile(r"^\*\* (Error|Fatal)\b")
#  "UVM_ERROR <file>(<line>) @ <time>: <component> [<ID>] <message>"
ERROR_ID_RE = re.compile(r"^UVM_ERROR\b.*? @ .*? \[([^\]]+)\] (.*)$")
#  the non-empty checks of the monitors and scoreboards
EMPTY_RUN_RE = re.compile(r"^no transaction (observed|compared) during the test")


def log_lines(log_path):
    """The log's lines without the transcript prefix '# '."""
    text = log_path.read_text(encoding="utf-8", errors="replace")
    return [raw.lstrip("# ").rstrip() for raw in text.splitlines()]


def uvm_severity_counts(log_path):
    """Return {'UVM_ERROR': n, 'UVM_FATAL': n}, from the report summary when present."""
    counts = {"UVM_ERROR": 0, "UVM_FATAL": 0}
    if not log_path.exists():
        return None

    summary_found = False
    messages = {"UVM_ERROR": 0, "UVM_FATAL": 0}
    for line in log_lines(log_path):
        match = SUMMARY_RE.match(line)
        if match:
            summary_found = True
            counts[match.group(1)] = int(match.group(2))
            continue
        #  an individual report line, e.g. "UVM_ERROR path/file.sv(93) @ 4995000: ..."
        hit = MESSAGE_RE.search(line)
        if hit and not line.startswith("---"):
            messages[hit.group(1)] += 1
    return counts if summary_found else messages


def judge(log, exit_code, expected_ids):
    """Return (passed, errors, fatals, verdict) for one run.

    A run passes only when vsim exited cleanly, UVM reached its report summary, nothing
    failed outside UVM, and the UVM errors are as expected: none, or, with expected_ids,
    at least one and all of them reported under those IDs.
    """
    counts = uvm_severity_counts(SIM_DIR / log)
    if counts is None:
        return False, None, None, f"{log} not found; cannot judge the run"

    errors, fatals = counts["UVM_ERROR"], counts["UVM_FATAL"]

    def fail(reason):
        return False, errors, fatals, f"FAILED: {reason}"

    lines = log_lines(SIM_DIR / log)
    tool_error = next((line for line in lines if TOOL_ERROR_RE.match(line)), None)
    if tool_error:
        return fail(f"simulator error: {tool_error}")
    if fatals:
        return fail("UVM_FATAL was reported")
    if not any(FINISHED_RE.match(line) for line in lines):
        return fail("no UVM report summary, so the test did not run to its end")
    if exit_code != 0:
        return fail(f"vsim exited with code {exit_code}")

    if not expected_ids:
        return fail("UVM_ERROR was reported") if errors else (True, errors, fatals, "PASSED")

    found = [m.groups() for m in map(ERROR_ID_RE.match, lines) if m]
    if any(EMPTY_RUN_RE.match(message) for _, message in found):
        return fail("a monitor or scoreboard saw no transaction")
    unexpected = sorted({i for i, _ in found} - set(expected_ids))
    if unexpected:
        return fail("UVM_ERROR from an unexpected ID: " + ", ".join(unexpected))
    if not found:
        return fail("errors were expected but none were reported")
    return True, errors, fatals, "PASSED: expected errors were reported"


def report_simulation(args, exit_code):
    """Print the UVM outcome and return the process exit code."""
    passed, errors, fatals, verdict = judge(args.log, exit_code, args.allow_uvm_errors)
    if errors is not None:
        print(f"[sim.py: report] UVM_ERROR: {errors}, UVM_FATAL: {fatals} (see {args.log})")
    print(f"[sim.py: report] {verdict}")
    return 0 if passed else 1


#  ---------------------------------------------------------------------------
#  Subcommands
#  ---------------------------------------------------------------------------

def cmd_init(args):
    paths = uvm_paths(args.questa_home)
    work = SIM_DIR / "work"
    if work.exists():
        shutil.rmtree(work)
    run_tool("init", ["vlib", "work"])
    run_tool("init", ["vmap", "-suppress", SUPPRESS, UVM_VERSION, paths["lib"]])
    run_tool("init", ["vmap", "-suppress", SUPPRESS, "work", "./work"])
    return 0


def cmd_compile(args):
    run_tool("compile", vlog_src_argv(args))
    run_tool("compile", vlog_tb_argv(args))
    return 0


def cmd_optimize(args):
    run_tool("optimize", vopt_argv(args))
    return 0


def cmd_reload_do(args):
    """Write reload.do for re-running inside an already-open Visualizer."""
    #  -c / -visualizer are dropped so the command reloads the current Visualizer
    #  kernel instead of spawning a new Visualizer process
    reload_vsim = [a for a in vsim_base_argv(args) if a not in ("-c", "-visualizer")]
    text = "\n".join([
        "# Auto-generated by sim.py. In Visualizer Tcl console, type: do reload.do",
        "# It quits the current sim, recompiles, reloads design, and re-runs --",
        "# all inside the current Visualizer process.",
        "quit -sim",
        " ".join(vlog_src_argv(args)),
        " ".join(vlog_tb_argv(args)),
        " ".join(vopt_argv(args)),
        f"vsim {' '.join(reload_vsim)} -do {{{run_do_script(args, until_end=False)}}}",
    ]) + "\n"
    (SIM_DIR / "reload.do").write_text(text, encoding="utf-8")
    print("[sim.py: reload-do] wrote reload.do")
    return 0


def simulate(args, until_end=True, quiet=False):
    """Run vsim once with the current options and return its exit code.

    The log and coverage file follow args.
    """
    if args.cov:
        (SIM_DIR / COV_DIR).mkdir(exist_ok=True)
    (SIM_DIR / args.log).parent.mkdir(parents=True, exist_ok=True)
    #  a vsim that never starts must not be judged on the previous run's log
    (SIM_DIR / args.log).unlink(missing_ok=True)
    label = "run-all" if until_end else "run-time"
    argv = ["vsim"] + vsim_base_argv(args) + ["-do", run_do_script(args, until_end)]
    return run_tool(label, argv, check=False, no_stdin=(args.debug != 2), quiet=quiet)


def cmd_run(args):
    cmd_reload_do(args)
    until_end = not args.timed
    exit_code = simulate(args, until_end)
    if not until_end:
        #  a partial run says nothing about pass or fail
        counts = uvm_severity_counts(SIM_DIR / args.log) or {}
        print(f"[sim.py: report] partial run, UVM_ERROR: {counts.get('UVM_ERROR', '?')}, "
              f"UVM_FATAL: {counts.get('UVM_FATAL', '?')} (see {args.log})")
        return 0
    return report_simulation(args, exit_code)


def cmd_all(args):
    cmd_init(args)
    cmd_compile(args)
    cmd_optimize(args)
    return cmd_run(args)


def cmd_cov_merge(args, ucdbs=None):
    """Merge saved coverage into sum.ucdb: the given runs, or every run in cov/."""
    if ucdbs is None:
        ucdbs = sorted(str(f.relative_to(SIM_DIR).as_posix())
                       for f in (SIM_DIR / COV_DIR).glob("*.ucdb"))
    if not ucdbs:
        sys.exit("[sim.py: cov-merge] no coverage to merge; run with --cov 1 first")
    run_tool("cov-merge", ["vcover", "merge", "-out", "sum.ucdb"] + ucdbs)
    return 0


def cmd_cov_report(args):
    cmd_cov_merge(args)
    run_tool("cov-report",
             ["vcover", "report", "-details", "-html", "-output", "cov_rpt_html", "sum.ucdb"])
    return 0


def cmd_visualizer(args):
    argv = ["visualizer", "-designfile", "design.bin", "-wavefile", "qwave.db"]
    if (SIM_DIR / "sum.ucdb").exists():
        argv += ["-viewcov", "sum.ucdb"]
    argv += ["-do", "if {[file exists wave.do]} {do wave.do};"]
    print(f"[sim.py: visualizer] {' '.join(argv)}", flush=True)
    flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
    subprocess.Popen([tool_path(argv[0])] + argv[1:], cwd=SIM_DIR, creationflags=flags)
    print("[sim.py: visualizer] launched in a new window, please wait for it to load...")
    return 0


def read_regress_list(path):
    """Parse the test list, one test per line:

        <test> <stage>[,<stage>...] [allow-uvm-errors=<ID>[,<ID>...]]
    """
    option = "allow-uvm-errors="
    entries = []
    for n, raw in enumerate((SIM_DIR / path).read_text(encoding="utf-8").splitlines(), 1):
        fields = raw.split("#", 1)[0].split()
        if not fields:
            continue
        if len(fields) < 2:
            sys.exit(f"[sim.py: regress] {path}:{n}: expected '<test> <stages> [{option}<ID>]'")
        test, stages, opts = fields[0], fields[1].split(","), fields[2:]
        if any(s not in STAGES for s in stages) or any(not o.startswith(option) for o in opts):
            sys.exit(f"[sim.py: regress] {path}:{n}: unknown stage or option in {raw.strip()!r}")
        expected_ids = [i for o in opts for i in o[len(option):].split(",") if i]
        if opts and not expected_ids:
            sys.exit(f"[sim.py: regress] {path}:{n}: {option} needs at least one report ID")
        entries.append((test, stages, expected_ids))
    return entries


def cmd_regress(args):
    """Build once, run every test tagged for --stage over --seeds random seeds, summarize."""
    if args.stage is None:
        sys.exit("[sim.py: regress] --stage is required: " + ", ".join(STAGES))
    entries = [e for e in read_regress_list(args.list) if args.stage in e[1]]
    if not entries:
        sys.exit(f"[sim.py: regress] no test in {args.list} is tagged '{args.stage}'")

    #  only the coverage stage pays for coverage instrumentation
    args.cov = 1 if args.stage == "cov" else 0
    if not args.uvm_timeout:
        args.uvm_timeout = REGRESS_UVM_TIMEOUT
    cmd_init(args)
    cmd_compile(args)
    cmd_optimize(args)

    stage_dir = SIM_DIR / LOG_DIR / args.stage
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    if args.stage == "cov" and (SIM_DIR / COV_DIR).exists():
        shutil.rmtree(SIM_DIR / COV_DIR)

    #  random seeds, recorded in every log name and in the summary for replay with
    #  'run --test <test> --seed <seed>'
    rng = random.SystemRandom()
    rows = []
    for test, _, allow in entries:
        for _ in range(args.seeds):
            args.test, args.allow_uvm_errors = test, allow
            args.seed = str(rng.randrange(1, 2**31))
            args.log = f"{LOG_DIR}/{args.stage}/{run_name(args)}.log"
            print(f"[sim.py: regress] {args.stage}: {test} seed {args.seed}", flush=True)
            exit_code = simulate(args, quiet=True)
            passed, errors, fatals, verdict = judge(args.log, exit_code, allow)
            print(f"[sim.py: regress]   {verdict}", flush=True)
            rows.append((test, args.seed, passed, errors, fatals, args.log))

    width = max(len(r[0]) for r in rows)
    lines = [f"stage {args.stage}",
             f"{'test':<{width}}  {'seed':>10}  result  errors  fatals  log"]
    for test, seed, passed, errors, fatals, log in rows:
        lines.append(f"{test:<{width}}  {seed:>10}  {'PASS' if passed else 'FAIL':<6}  "
                     f"{str(errors):>6}  {str(fatals):>6}  {log}")
    failed = sum(1 for r in rows if not r[2])
    lines.append(f"{len(rows) - failed} of {len(rows)} runs passed")
    summary = "\n".join(lines)
    print(summary)
    (stage_dir / "summary.txt").write_text(summary + "\n", encoding="utf-8")

    if args.stage == "cov":
        #  coverage counts only from runs that passed
        ucdbs = [f"{COV_DIR}/{test}_{seed}.ucdb" for test, seed, passed, *_ in rows if passed]
        missing = [u for u in ucdbs if not (SIM_DIR / u).exists()]
        if missing:
            print("[sim.py: regress] passing runs saved no coverage: " + ", ".join(missing))
        ucdbs = [u for u in ucdbs if u not in missing]
        if ucdbs:
            cmd_cov_merge(args, ucdbs)
            run_tool("cov-report", ["vcover", "report", "-details", "-html",
                                    "-output", "cov_rpt_html", "sum.ucdb"])
        if failed:
            print(f"[sim.py: regress] coverage of {failed} failing run(s) left out of sum.ucdb")
    return 1 if failed else 0


def cmd_clean(args):
    print("[sim.py: clean] remove generated simulation outputs")
    for name in CLEAN_DIRS:
        path = SIM_DIR / name
        if path.is_dir():
            shutil.rmtree(path)
            print(f"  - {name}/")
    for name in CLEAN_FILES:
        path = SIM_DIR / name
        if path.is_file():
            path.unlink()
            print(f"  - {name}")
    return 0


#  ---------------------------------------------------------------------------
#  Command line
#  ---------------------------------------------------------------------------

COMMANDS = {
    "init": cmd_init,
    "compile": cmd_compile,
    "optimize": cmd_optimize,
    "run": cmd_run,
    "all": cmd_all,
    "reload-do": cmd_reload_do,
    "cov-merge": cmd_cov_merge,
    "cov-report": cmd_cov_report,
    "visualizer": cmd_visualizer,
    "regress": cmd_regress,
    "clean": cmd_clean,
}


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="sim.py",
        description="QuestaSim UVM simulation flow for " + TB_MODULE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "commands:\n"
            "  init        initialize the simulation library\n"
            "  compile     compile RTL and TB files\n"
            "  optimize    optimize the compiled design\n"
            "  run         load the design and run (add --timed for SIM_TIME only)\n"
            "  all         init + compile + optimize + run\n"
            "  reload-do   write reload.do for in-Visualizer iteration\n"
            "  cov-merge   merge the coverage DB into sum.ucdb\n"
            "  cov-report  generate the HTML coverage report\n"
            "  visualizer  launch Visualizer on qwave.db\n"
            "  regress     run the tests tagged --stage (smoke, check, cov) in the test\n"
            "              list over --seeds random seeds; logs/<stage>/summary.txt\n"
            "  clean       remove generated simulation data\n"
        ),
    )
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--test", default=DEFAULT_TEST, help="UVM test class to run")
    parser.add_argument("--seed", default="0", help="randomization seed")
    parser.add_argument("--debug", type=int, choices=[0, 1, 2], default=0,
                        help="0: batch, 1: record waves, 2: live simulation")
    parser.add_argument("--cov", type=int, choices=[0, 1], default=1,
                        help="code and functional coverage collection")
    parser.add_argument("--on-stop", choices=["stop", "exit"], default="stop",
                        help="what vsim does at $finish")
    parser.add_argument("--sim-time", default="0", help="run length for --timed")
    parser.add_argument("--timed", action="store_true",
                        help="run for --sim-time instead of to the end")
    parser.add_argument("--allow-uvm-errors", default="", metavar="ID[,ID...]",
                        help="the run must report UVM_ERROR, and only under these report IDs "
                             "(fault-injection tests)")
    parser.add_argument("--questa-home", default=DEFAULT_QUESTA_HOME,
                        help="QuestaSim installation directory")
    parser.add_argument("--pmi-lib", default=DEFAULT_PMI_LIB,
                        help="vendor simulation library to search for undefined RTL modules "
                             "(Lattice PMI); empty disables the search")
    parser.add_argument("--uvm-timeout", default="",
                        help="UVM global timeout with a unit, e.g. 500us; regress "
                             "defaults to " + REGRESS_UVM_TIMEOUT)
    parser.add_argument("--stage", choices=STAGES, help="regress: which tagged tests to run")
    parser.add_argument("--list", default=REGRESS_LIST, help="regress: the test list")
    parser.add_argument("--seeds", type=int, default=1,
                        help="regress: random seeds per test")
    parser.add_argument("--vopt-args", default="", help="extra vopt options")
    parser.add_argument("--vsim-args", default="", help="extra vsim options")

    args = parser.parse_args(argv)
    args.vopt_args = args.vopt_args.split()
    args.vsim_args = args.vsim_args.split()
    args.allow_uvm_errors = [i for i in args.allow_uvm_errors.split(",") if i]
    args.log = SIM_LOG
    return args


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
