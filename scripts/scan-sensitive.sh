#!/usr/bin/env bash
# Fail if a tracked or staged file holds an AWS account ID, a concrete ARN, an access key, or a private key.
# Output shows file and line only, never the matched value.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
bad=0
files=$(git ls-files; git diff --cached --name-only)
scan() {  # $1 description, $2 regex
  hits=$(echo "$files" | sort -u | xargs grep -InE "$2" 2>/dev/null | cut -d: -f1,2 | head -20)
  if [ -n "$hits" ]; then echo "FOUND $1:"; echo "$hits" | sed 's/^/  /'; bad=1; fi
}
scan "12-digit account ID" '(^|[^0-9A-Za-z])[0-9]{12}([^0-9A-Za-z]|$)'
scan "concrete ARN" 'arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:[0-9]{12}:'
scan "access key ID" '(AKIA|ASIA)[A-Z0-9]{16}'
scan "private key" 'BEGIN [A-Z ]*PRIVATE KEY'
scan "CloudFront hostname" '[a-z0-9]{13,14}\.cloudfront\.net'
scan "Cognito pool ID" '(us|eu|ap)-[a-z]+-[0-9]_[A-Za-z0-9]{9}'
[ $bad -eq 0 ] && echo "scan clean"
exit $bad
