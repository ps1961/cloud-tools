# Windows PowerShell 5.1 / PowerShell 7. Uses OpenSSH. No passwords in the report.
param([string]$Server, [int]$Port=22)
$ErrorActionPreference='Stop'
if (!$Server) { $Server=Read-Host 'SSH destination (user@185.23.239.167 or SSH alias)' }
if ($Server -notmatch '^([a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9][a-zA-Z0-9.-]*$' -or $Port -lt 1 -or $Port -gt 65535) {throw 'Expected user@185.23.239.167 or a host alias and a valid port'}
$domain='webcoding.live'
$report=Join-Path $PSScriptRoot ('WebCoding-check-'+(Get-Date -Format yyyyMMdd-HHmmss)+'.txt')
$dns=foreach($name in 'webcoding.live','www.webcoding.live','api.webcoding.live'){
  foreach($type in 'A','AAAA'){
    try {Resolve-DnsName -Name $name -Type $type -DnsOnly -ErrorAction Stop | Where-Object IPAddress | ForEach-Object {"$name $type $($_.IPAddress)"}}
    catch { "$name $type unavailable" }
  }
}
"DNS (Windows) $domain" | Out-File $report -Encoding UTF8
$dns | Out-File $report -Encoding UTF8 -Append
$check=@'
#!/usr/bin/env bash
# Read-only. No sudo, no credential files, no client records.
set -u
domain=webcoding.live
echo '=== WebCoding preflight ==='
grep '^PRETTY_NAME=' /etc/os-release 2>/dev/null || echo 'OS unknown'
uname -m
printf 'Python: '; python3 --version || true
python3 -c 'import venv,ensurepip;print("venv: OK")' 2>/dev/null || echo 'venv: unavailable'
printf 'PID 1: '; ps -p 1 -o comm=
df -h / | tail -1
for cmd in nginx caddy apache2 certbot docker; do
  command -v "$cmd" || echo "$cmd not in PATH"
done
if command -v systemctl >/dev/null; then
  for s in nginx caddy apache2 webcoding claude-gateway; do
    printf '%s: ' "$s"; systemctl is-active "$s" 2>/dev/null || true
  done
fi
echo 'Listening TCP ports (80/443/8080/18081 only):'
if command -v ss >/dev/null; then
  ss -H -ltn | awk '$4 ~ /:(80|443|8080|18081)$/ {print $4}'
else echo 'ss unavailable'; fi
for f in /opt/webcoding /etc/webcoding /etc/systemd/system/webcoding.service /etc/nginx/conf.d/webcoding.conf /var/lib/webcoding; do
  if test -e "$f"; then echo "Already exists: $f"; fi
done
for name in "$domain" "www.$domain" "api.$domain"; do
echo "DNS: $name (expected 185.23.239.167)" 
getent ahosts "$name" | awk '{print $1}' | sort -u
done
echo '=== end ==='
'@
$check.Replace("`r","") | ssh.exe -T -p $Port -o ConnectTimeout=12 $Server "tr -d '\015' | bash -s" | Tee-Object -Variable result
$exit=$LASTEXITCODE
$result | Out-File $report -Encoding UTF8 -Append
if($exit -ne 0){throw "SSH failed ($exit). DNS report: $report"}
Write-Host "Report: $report"
