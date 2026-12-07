#!/usr/bin/env bash
# Run with: bash setup.sh (Linux, macOS, WSL or Git Bash).
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

for command in poetry git; do
  if ! command -v "$command" >/dev/null 2>&1; then
    printf 'Required command is missing: %s\n' "$command" >&2
    exit 1
  fi
done

if [[ -n "${SMPL_PYTHON:-}" ]]; then
  fitting_python=("$SMPL_PYTHON")
elif command -v python3.13 >/dev/null 2>&1; then
  fitting_python=(python3.13)
elif command -v py >/dev/null 2>&1; then
  fitting_python=(py -3.13)
else
  printf 'Install Python 3.13 or set SMPL_PYTHON to its executable.\n' >&2
  exit 1
fi
"${fitting_python[@]}" -c 'import sys; assert sys.version_info[:2] == (3, 13), "SMPL setup requires Python 3.13"'

poetry install

if [[ ! -d .venv-smpl ]]; then
  "${fitting_python[@]}" -m venv .venv-smpl
fi
if [[ -f .venv-smpl/Scripts/python.exe ]]; then
  smpl_python=.venv-smpl/Scripts/python.exe
else
  smpl_python=.venv-smpl/bin/python
fi
"$smpl_python" -c 'import sys; assert sys.version_info[:2] == (3, 13), "Existing .venv-smpl must use Python 3.13"'

initialize_checkout() {
  local repository="$1" directory="$2" commit="$3"
  if [[ ! -e "$directory" ]]; then
    git clone --depth 1 "$repository" "$directory"
    git -C "$directory" fetch --depth 1 origin "$commit"
    git -C "$directory" checkout --detach "$commit"
  fi
  if [[ "$(git -C "$directory" rev-parse HEAD)" != "$commit" ]]; then
    printf 'Unexpected checkout revision in %s. Existing files were preserved.\n' "$directory" >&2
    exit 1
  fi
}

mkdir -p data/smpl_tools data/npy data/skeletons data/originals data/labels
initialize_checkout https://github.com/cseeyangchen/smplifyx-skeleton.git \
  data/smpl_tools/smplifyx-skeleton 245b8e354df1959551a0a033692be765e22e1d5b
initialize_checkout https://github.com/nghorbani/human_body_prior.git \
  data/smpl_tools/human_body_prior 1936f38aec4bb959f6a8bf4ed304b6aafb42fa30
initialize_checkout https://github.com/nghorbani/configer.git \
  data/smpl_tools/configer 5f2b82e5aa847e79b6434d949d8e4c42ab0659ba

"$smpl_python" src/backend/smpl/prepare_dependencies.py
"$smpl_python" -m pip install 'torch==2.15.0+cpu' --index-url https://download.pytorch.org/whl/cpu
"$smpl_python" -m pip install -r src/backend/smpl/requirements-smpl.txt
"$smpl_python" src/backend/smpl/prepare_dependencies.py
"$smpl_python" -m pip install ./data/smpl_tools/configer ./data/smpl_tools/human_body_prior
"$smpl_python" -m pip check

printf '\nBackend and SMPL CPU environment installed.\n'
for model in src/backend/models_smplx_v1_1/models/smplx/SMPLX_NEUTRAL.npz \
  src/backend/vposer_v1_0/snapshots/TR00_E096.pt; do
  if [[ ! -f "$model" ]]; then
    printf 'Licensed model still required: %s (see SMPL.md)\n' "$model"
  fi
done
printf 'Frontend setup: cd src/frontend && npm install\n'
