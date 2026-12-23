#!/bin/sh
# No provider calls, account access, or deployment. CI exercises the TCP test too.
set -eu
cd "$(dirname "$0")"
case "${1-}" in
  "") unset OPENCOMPANY_TEST_NO_LISTEN ;;
  --no-listen) export OPENCOMPANY_TEST_NO_LISTEN=1 ;;
  *) echo 'Usage: ./check.sh [--no-listen]' >&2; exit 2 ;;
esac
# Keys exported in this shell must never influence the tests.
unset OPENAI_API_KEY ANTHROPIC_API_KEY GEMINI_API_KEY DEEPSEEK_API_KEY XAI_API_KEY MISTRAL_API_KEY \
  DASHSCOPE_API_KEY ZAI_API_KEY GROQ_API_KEY OPENROUTER_API_KEY
python=${PYTHON:-python3}
"$python" -B -m unittest discover -s tests -v
"$python" -B -m opencompany.preview --check
# Use the same Node major as CI when a local NVM install is available.
node_bin=node
for candidate in "${NVM_DIR:-$HOME/.nvm}"/versions/node/v22.*/bin/node; do
  if [ -x "$candidate" ]; then node_bin=$candidate; break; fi
done
"$node_bin" --version
for test_file in tests/test_*.cjs; do "$node_bin" "$test_file"; done
