#!/usr/bin/env bash
# Control the flop pre-solve run in the background.
#
#   solve_ctl.sh resume   start the run, or continue it if paused
#   solve_ctl.sh pause    freeze it instantly (no work lost; it keeps its memory)
#   solve_ctl.sh stop     end it (the flop in progress is redone next time)
#   solve_ctl.sh status   show state and the last progress lines
#
# Settings can be overridden with environment variables:
#   SOLVER_DIR (default ~/TexasSolver), SPOTS (default: every spot, finished ones are skipped),
#   DEPTHS (default 100,40,20 bb; finished ones are skipped),
#   PYTHON (default: the "poker" conda env if present, else python3)

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE="$PROJECT/data/solver_postflop"
PIDFILE="$STATE/run.pid"
LOG="$STATE/run.log"
SOLVER_DIR="${SOLVER_DIR:-$HOME/TexasSolver}"
# Batch 2 (SB, MP, UTG vs BB) after batch 1 (BTN, CO); finished flops are skipped
SPOTS="${SPOTS:-BTN_BB,CO_BB,SB_BB,MP_BB,UTG_BB}"
# Batch 3: the same spots at 40bb, then 20bb (100bb is done and gets skipped)
DEPTHS="${DEPTHS:-100,40,20}"
if [ -z "$PYTHON" ]; then
    for p in "$HOME/miniconda3/envs/poker/bin/python" "$HOME/anaconda3/envs/poker/bin/python"; do
        [ -x "$p" ] && PYTHON="$p" && break
    done
    PYTHON="${PYTHON:-python3}"
fi
mkdir -p "$STATE"

running_pid() {
    [ -f "$PIDFILE" ] || return 1
    local pid; pid="$(cat "$PIDFILE")"
    kill -0 "$pid" 2>/dev/null && echo "$pid" && return 0
    rm -f "$PIDFILE"; return 1
}

is_paused() {  # state T = stopped
    [ "$(ps -o stat= -p "$1" 2>/dev/null | cut -c1)" = "T" ]
}

case "$1" in
    resume|start)
        if pid="$(running_pid)"; then
            kill -CONT -- "-$pid" && echo "resumed (pid $pid)"
        else
            cd "$PROJECT" || exit 1
            setsid nohup "$PYTHON" -u scripts/presolve_flops.py \
                --solver-dir "$SOLVER_DIR" --spots "$SPOTS" --depths "$DEPTHS" >>"$LOG" 2>&1 < /dev/null &
            echo $! > "$PIDFILE"
            echo "started (pid $!), log: $LOG"
        fi
        ;;
    pause)
        if pid="$(running_pid)"; then
            kill -STOP -- "-$pid" && echo "paused (pid $pid)"
        else
            echo "not running"
        fi
        ;;
    stop)
        if pid="$(running_pid)"; then
            kill -CONT -- "-$pid" 2>/dev/null
            kill -TERM -- "-$pid" && rm -f "$PIDFILE" && echo "stopped"
        else
            echo "not running"
        fi
        ;;
    status)
        if pid="$(running_pid)"; then
            if is_paused "$pid"; then echo "PAUSED (pid $pid)"; else echo "RUNNING (pid $pid)"; fi
        else
            echo "not running"
        fi
        [ -f "$LOG" ] && tail -n 3 "$LOG"
        ;;
    *)
        echo "usage: $0 resume|pause|stop|status"; exit 1
        ;;
esac
