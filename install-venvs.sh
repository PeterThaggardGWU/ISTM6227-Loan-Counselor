#!/usr/bin/env bash
# Set up a new machine: one virtual environment per component, with its packages installed.
#
#   bash install-venvs.sh                      # all four: orchestrator, lender_match, risk, policy
#   bash install-venvs.sh risk policy          # only these
#   bash install-venvs.sh --fresh lender_match # delete and rebuild the venv first
#
# Runs in Git Bash on Windows and in bash on macOS and Linux, from any folder
# ("bash install-venvs.sh" works even where the file isn't marked executable).
#
#   Component      Python  Installs from        Also
#   orchestrator   3.12    requirements.txt     ../shared and the orchestrator itself (editable);
#                                               copies .env.example to .env if there is no .env, then
#                                               asks for the Claude API key if .env has none (when no
#                                               one can answer, it's left empty and marked change-me)
#   lender_match   3.11    requirements.txt     PyTorch (CPU) from download.pytorch.org, and pytest
#   risk           3.12    requirements.in
#   policy         3.12    requirements.in      downloads the embedding model once (~65 MB)
#
# Safe to run again: an existing venv is kept and pip only installs what's missing or changed.
# A venv on the wrong Python version is reported, not touched: rerun with --fresh to rebuild it.
# Needs internet. It doesn't start any service; see README.md "Try it out" for that.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ALL=(orchestrator lender_match risk policy)

python_version_for() {
    case "$1" in
        lender_match) echo 3.11 ;;
        *)            echo 3.12 ;;
    esac
}

# ── arguments ────────────────────────────────────────────────────────────────
FRESH=0
WANTED=()
for arg in "$@"; do
    case "$arg" in
        --fresh)   FRESH=1 ;;
        -h|--help) sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        orchestrator|lender_match|risk|policy) WANTED+=("$arg") ;;
        *) echo "Unknown argument: $arg (components: ${ALL[*]}; option: --fresh)"; exit 2 ;;
    esac
done
[ ${#WANTED[@]} -eq 0 ] && WANTED=("${ALL[@]}")

# ── finding Python ───────────────────────────────────────────────────────────
version_of() {   # "3.12" for a python command (may be several words, e.g. "py -3.12"), or nothing
    $1 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null | tr -d '\r'
}

find_python() {  # a command that runs Python $1, or nothing
    local want="$1" cand
    for cand in "py -$want" "python$want" "python3" "python"; do
        if [ "$(version_of "$cand")" = "$want" ]; then
            echo "$cand"
            return
        fi
    done
}

venv_python() {  # the venv's own python: Scripts/ on Windows, bin/ elsewhere
    if [ -x "$1/.venv/Scripts/python.exe" ]; then echo "$1/.venv/Scripts/python.exe"
    else echo "$1/.venv/bin/python"; fi
}

install_hint() {
    case "$(uname -s)" in
        MINGW*|MSYS*|CYGWIN*) echo "Install Python $1 from python.org (it includes the 'py' launcher), then rerun." ;;
        Darwin)               echo "Install Python $1 (python.org, or: brew install python@$1), then rerun." ;;
        *)                    echo "Install Python $1 (e.g. your package manager, pyenv or conda), then rerun." ;;
    esac
}

# ── orchestrator/.env ───────────────────────────────────────────────────────
PLACEHOLDER="# change-me: paste your Claude API key after ANTHROPIC_API_KEY= below (or rerun bash install-venvs.sh orchestrator)"

set_key() {  # set_key FILE VALUE: rewrite the ANTHROPIC_API_KEY line; an empty VALUE gets the change-me note above it
    local file="$1" value="$2" tmp="$1.tmp" line
    : > "$tmp" || return 1
    while IFS= read -r line || [ -n "$line" ]; do
        case "$line" in
            "# change-me:"*) ;;                                     # drop an old note; rewritten below
            ANTHROPIC_API_KEY=*)
                [ -z "$value" ] && printf '%s\n' "$PLACEHOLDER" >> "$tmp"
                printf 'ANTHROPIC_API_KEY=%s\n' "$value" >> "$tmp" ;;
            *) printf '%s\n' "$line" >> "$tmp" ;;
        esac
    done < "$file"
    mv "$tmp" "$file"
}

setup_env() {    # copy the template, then ask for the Claude key if there isn't one yet
    local dir="$1" env="$1/.env" current key
    if [ ! -f "$env" ]; then
        cp "$dir/.env.example" "$env" || return 1
        echo "Created orchestrator/.env from .env.example (the team's settings, no key)."
    else
        echo "orchestrator/.env already exists; its settings are left as they are."
    fi
    chmod 600 "$env" 2>/dev/null

    current="$(grep -m1 '^ANTHROPIC_API_KEY=' "$env" | cut -d= -f2- | tr -d '\r[:space:]')"
    if [ -n "$current" ] && [ "$current" != "change-me" ]; then
        echo "It already has a Claude API key; left as it is."
        return 0
    fi

    if [ -t 0 ]; then                  # a person at the keyboard
        echo
        echo "Claude API key (from your Claude Console organization; calls are billed to it)."
        echo "Paste it and press Enter; it isn't shown. Press Enter alone to skip: the app then runs without Claude."
        IFS= read -rs -p "ANTHROPIC_API_KEY: " key
        echo
        key="$(printf '%s' "$key" | tr -d '\r[:space:]')"
    else
        key=""
        echo "No one to ask (not run from a terminal), so the key is left empty."
    fi

    set_key "$env" "$key" || return 1
    chmod 600 "$env" 2>/dev/null       # only you can read it (macOS/Linux; Windows ignores this)
    if [ -n "$key" ]; then
        echo "Saved the key in orchestrator/.env (not shown; .env is never committed)."
        case "$key" in sk-ant-*) ;; *) echo "Warning: Anthropic keys start with sk-ant-; check the one you pasted." ;; esac
    else
        echo "orchestrator/.env has no key yet; it's marked change-me. Without one, Claude stays off and the rest works."
    fi
}

# ── one component ────────────────────────────────────────────────────────────
setup() {
    local comp="$1" dir="$ROOT/$1" want py vpy have req
    want="$(python_version_for "$comp")"
    echo
    echo "════ $comp (Python $want) ════"

    if [ "$FRESH" = 1 ] && [ -d "$dir/.venv" ]; then
        echo "Deleting the old venv ..."
        rm -rf "$dir/.venv"
    fi

    if [ -d "$dir/.venv" ]; then
        vpy="$(venv_python "$dir")"
        have="$(version_of "$vpy")"
        if [ "$have" != "$want" ]; then
            echo "Its venv runs Python ${have:-?}, not $want. Rerun with: bash install-venvs.sh --fresh $comp"
            return 1
        fi
        echo "Keeping the existing venv (Python $have)."
    else
        py="$(find_python "$want")"
        if [ -z "$py" ]; then
            echo "Python $want not found. $(install_hint "$want")"
            return 1
        fi
        echo "Creating the venv with: $py"
        (cd "$dir" && $py -m venv .venv) || return 1
        vpy="$(venv_python "$dir")"
    fi

    # pip runs from the component's folder: requirements files use relative paths (-e ../shared).
    if [ -f "$dir/requirements.txt" ]; then req=requirements.txt; else req=requirements.in; fi
    echo "Installing $req (a few minutes the first time) ..."
    (cd "$dir" && "$vpy" -m pip install --upgrade pip --quiet --disable-pip-version-check) || return 1
    (cd "$dir" && "$vpy" -m pip install -r "$req" --disable-pip-version-check) || return 1

    case "$comp" in
        orchestrator)
            setup_env "$dir" || return 1 ;;
        lender_match)   # its frozen requirements.txt leaves out the test tools that requirements.in lists
            (cd "$dir" && "$vpy" -m pip install pytest pytest-asyncio --disable-pip-version-check --quiet) || return 1 ;;
        policy)
            if (cd "$dir" && "$vpy" -c 'import sys; from policyrag import embed; sys.exit(0 if embed.load()[0] else 1)' 2>/dev/null); then
                echo "The embedding model is already downloaded."
            else
                echo "Downloading the embedding model (~65 MB, once per machine) ..."
                (cd "$dir" && "$vpy" fetch_model.py) || return 1
            fi ;;
    esac

    echo "Checking it imports ..."
    case "$comp" in
        orchestrator) (cd "$dir" && "$vpy" -c 'import navigator.graph, mrn_shared, streamlit') ;;
        lender_match) (cd "$dir" && "$vpy" -c 'import lightgbm, torch, sklearn, fastapi') ;;
        risk)         (cd "$dir" && "$vpy" -c 'import lightgbm, fastapi') ;;
        policy)       (cd "$dir" && "$vpy" -c 'import policyrag, fastapi') ;;
    esac || return 1
    echo "$comp: ready."
}

# ── run ──────────────────────────────────────────────────────────────────────
echo "Setting up: ${WANTED[*]}  (in $ROOT)"
if [ "$(uname -s)" = Darwin ]; then
    echo "macOS: LightGBM needs OpenMP. If an import of lightgbm fails, run: brew install libomp"
fi

OK=(); FAILED=()
for comp in "${WANTED[@]}"; do
    if setup "$comp"; then OK+=("$comp"); else FAILED+=("$comp"); fi
done

echo
echo "════ Summary ════"
[ ${#OK[@]} -gt 0 ]     && echo "Ready:  ${OK[*]}"
[ ${#FAILED[@]} -gt 0 ] && echo "Failed: ${FAILED[*]}  (scroll up for the first error)"
[ ${#FAILED[@]} -eq 0 ] && echo "Next: README.md \"Try it out\" (start the services, then the app)."
[ ${#FAILED[@]} -eq 0 ]
