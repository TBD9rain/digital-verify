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
#       Exit code reflects the UVM report: a run with UVM_ERROR/UVM_FATAL fails unless
#       --allow-uvm-errors is given (for tests that expect injected faults).
#
#   Author  : TBD9rain
#
#===================================================================================================


"""QuestaSim UVM simulation driver for the video verification platform."""

import argparse
import os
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

CLEAN_DIRS = ["work", ".visualizer", "cov_rpt_html", "cov_db", "__pycache__"]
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


def run_tool(label, argv, check=True, no_stdin=False):
    """Run one tool, echoing the command the way the Makefile echoed its target."""
    print(f"[sim.py: {label}] {' '.join(argv)}", flush=True)
    #  A batch vsim drops to its prompt on $stop; without a stdin it reads EOF there
    #  and quits, instead of waiting for a console that a script run does not have.
    stdin = subprocess.DEVNULL if no_stdin else None
    result = subprocess.run([tool_path(argv[0])] + argv[1:], cwd=SIM_DIR, stdin=stdin)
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
        argv += ["-coverage", "-coverstore", "cov_db"]
    argv += [
        f"+UVM_TESTNAME={args.test}", "-uvmtestname",
        "-sv_seed", str(args.seed),
        "-onfinish", args.on_stop,
    ] + args.vsim_args + [
        "-suppress", SUPPRESS, OPT_DESIGN, "-t", "1ps", "-l", SIM_LOG,
    ]
    return argv


def run_do_script(args, until_end):
    """Tcl fed to vsim -do, matching the Makefile's RUN_ALL_DO / RUN_TIME_DO."""
    lines = ["set UserTimeUnit ns;"]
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


def uvm_severity_counts(log_path):
    """Return {'UVM_ERROR': n, 'UVM_FATAL': n}, from the report summary when present."""
    counts = {"UVM_ERROR": 0, "UVM_FATAL": 0}
    if not log_path.exists():
        return None

    summary_found = False
    messages = {"UVM_ERROR": 0, "UVM_FATAL": 0}
    for raw in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.lstrip("# ").rstrip()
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


def report_simulation(args):
    """Print the UVM outcome and return the process exit code."""
    counts = uvm_severity_counts(SIM_DIR / SIM_LOG)
    if counts is None:
        print(f"[sim.py: report] {SIM_LOG} not found; cannot judge the run")
        return 1

    errors, fatals = counts["UVM_ERROR"], counts["UVM_FATAL"]
    print(f"[sim.py: report] UVM_ERROR: {errors}, UVM_FATAL: {fatals} (see {SIM_LOG})")

    if args.allow_uvm_errors:
        if fatals:
            print("[sim.py: report] FAILED: UVM_FATAL is never allowed")
            return 1
        if not errors:
            print("[sim.py: report] FAILED: errors were expected but none were reported")
            return 1
        print("[sim.py: report] PASSED: expected errors were reported")
        return 0

    if errors or fatals:
        print("[sim.py: report] FAILED")
        return 1
    print("[sim.py: report] PASSED")
    return 0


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


def cmd_run(args):
    cmd_reload_do(args)
    until_end = not args.timed
    label = "run-all" if until_end else "run-time"
    run_tool(label, ["vsim"] + vsim_base_argv(args) + ["-do", run_do_script(args, until_end)],
             check=False, no_stdin=(args.debug != 2))
    if not until_end:
        #  a partial run says nothing about pass or fail
        counts = uvm_severity_counts(SIM_DIR / SIM_LOG) or {}
        print(f"[sim.py: report] partial run, UVM_ERROR: {counts.get('UVM_ERROR', '?')}, "
              f"UVM_FATAL: {counts.get('UVM_FATAL', '?')} (see {SIM_LOG})")
        return 0
    return report_simulation(args)


def cmd_all(args):
    cmd_init(args)
    cmd_compile(args)
    cmd_optimize(args)
    return cmd_run(args)


def cmd_cov_merge(args):
    run_tool("cov-merge", ["vcover", "merge", "-out", "sum.ucdb", "cov_db"])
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
    parser.add_argument("--allow-uvm-errors", action="store_true",
                        help="a run is expected to report UVM_ERROR (fault-injection tests)")
    parser.add_argument("--questa-home", default=DEFAULT_QUESTA_HOME,
                        help="QuestaSim installation directory")
    parser.add_argument("--pmi-lib", default=DEFAULT_PMI_LIB,
                        help="vendor simulation library to search for undefined RTL modules "
                             "(Lattice PMI); empty disables the search")
    parser.add_argument("--vopt-args", default="", help="extra vopt options")
    parser.add_argument("--vsim-args", default="", help="extra vsim options")

    args = parser.parse_args(argv)
    args.vopt_args = args.vopt_args.split()
    args.vsim_args = args.vsim_args.split()
    return args


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
