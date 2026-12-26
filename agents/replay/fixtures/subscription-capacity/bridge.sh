# ── bridge ── not manifest code. The block under replay is one YAML data line, `claude: "<n>"`
# followed by a comment. Read as shell it is the word `claude:` with one argument, so this
# function is what makes the manifest's own line observable: it prints the pool size the line
# declares. Nothing here names the value.
claude:() { echo "subscription-capacity claude=$1"; }
