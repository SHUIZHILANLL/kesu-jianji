#!/usr/bin/env pwsh
# 推送到远端前自检：匿名身份 / 禁止入库路径 / 大文件 / 敏感词 / 本机绝对路径
# 用法：  powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_repo_anon.ps1
# 退出码：0 = 全部通过；1 = 存在阻断项
# 说明：本脚本只读，不修改仓库。docs 下的规范条文（如“禁止学号/校名”）不计入敏感词扫描范围。

$ErrorActionPreference = 'Continue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$top = git rev-parse --show-toplevel 2>$null
if (-not $top) { Write-Host "不在 git 仓库内" -ForegroundColor Red; exit 1 }
Set-Location $top

$fail = 0
function Section($t) { Write-Host "`n=== $t ===" -ForegroundColor Cyan }
function Fail($m) { Write-Host "  [失败] $m" -ForegroundColor Red; $script:fail = 1 }
function OK($m)   { Write-Host "  [通过] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  [注意] $m" -ForegroundColor Yellow }

$tracked = @(git -c core.quotepath=false ls-files)

Section "1. 禁止入库的路径"
$badPath = $tracked | Where-Object {
  $_ -match '^(data/|tools/)' -or
  $_ -match '(^|/)local\.properties$' -or
  $_ -match '^\.env$' -or
  $_ -match '\.(jks|keystore)$' -or
  ($_ -match '^samples/' -and $_ -match '\.(mp4|mov|mkv|avi|wav|jpg|jpeg|png)$')
}
if ($badPath) { $badPath | ForEach-Object { Fail "不应入库：$_" } } else { OK "无 data/、tools/、local.properties、.env、密钥库、真实素材" }

Section "2. 大文件（>5 MB）"
$big = @()
foreach ($f in $tracked) {
  if (Test-Path -LiteralPath $f -ErrorAction SilentlyContinue) {
    $len = (Get-Item -LiteralPath $f).Length
    if ($len -gt 5MB) { $big += [pscustomobject]@{ MB = [math]::Round($len / 1MB, 2); File = $f } }
  }
}
if ($big) { $big | ForEach-Object { Warn "$($_.MB) MB  $($_.File)" }; Warn "单个大文件请确认是否有必要入库" } else { OK "无超过 5 MB 的入库文件" }

Section "3. 提交作者（应为匿名代号）"
$authors = @(git -c core.quotepath=false log --format='%an <%ae>' 2>$null | Sort-Object -Unique)
if ($authors.Count -eq 0) { Warn "尚无提交记录" }
else {
  $authors | ForEach-Object { Write-Host "  $_" }
  $badAuthor = $authors | Where-Object { $_ -notmatch '^TeamA-Dev <teama-dev@users\.noreply\.github\.com>$' }
  if ($badAuthor) { Fail "存在非匿名作者，需清理历史后再推送" } else { OK "作者均为匿名代号" }
}

Section "4. 敏感词（业务代码与夹具范围）"
$scanPrefix = @('src/', 'web/', 'android/', 'tests/', 'fixtures/', 'README.md', 'pyproject.toml', '.env.example')
$scanFiles = $tracked | Where-Object { $p = $_; ($scanPrefix | Where-Object { $p -eq $_ -or $p.StartsWith($_) }).Count -gt 0 }
$scanFiles = $scanFiles | Where-Object { $_ -match '\.(py|json|html|js|css|kt|xml|kts|gradle|toml|txt|md)$' -or $_ -match '\.(example)$' }
$pat = '大学|学院|学号|实验室|@qq\.com|@163\.com|@gmail\.com|University|College'
$hit = @()
foreach ($f in $scanFiles) {
  if (Test-Path -LiteralPath $f -ErrorAction SilentlyContinue) {
    $r = Select-String -LiteralPath $f -Pattern $pat -Encoding UTF8 -ErrorAction SilentlyContinue
    if ($r) { $hit += $r }
  }
}
if ($hit) { $hit | Select-Object -First 10 | ForEach-Object { Fail "$($_.Path):$($_.LineNumber) $($_.Line.Trim())" } } else { OK "业务代码与夹具中未发现校名/学号/学校邮箱痕迹" }
Write-Host "  （docs/ 下的规范条文与检查记录不在此扫描范围）" -ForegroundColor DarkGray

Section "5. 本机绝对路径（D:\Users\... 之类）"
$pathPat = '[A-Za-z]:[\\/]+Users[\\/]+[A-Za-z0-9_.\-]+'
$pathFiles = $tracked | Where-Object { $_ -match '\.(py|json|html|js|css|kt|xml|kts|gradle|toml|txt|md)$' }
$pathHit = @()
foreach ($f in $pathFiles) {
  if (Test-Path -LiteralPath $f -ErrorAction SilentlyContinue) {
    # 排除本脚本自身（脚本里含示例模式）
    if ($f -eq 'scripts/check_repo_anon.ps1') { continue }
    $r = Select-String -LiteralPath $f -Pattern $pathPat -Encoding UTF8 -ErrorAction SilentlyContinue
    if ($r) { $pathHit += $r }
  }
}
if ($pathHit) { $pathHit | Select-Object -First 10 | ForEach-Object { Fail "$($_.Path):$($_.LineNumber) $($_.Line.Trim())" } } else { OK "未发现本机用户名绝对路径" }

Section "6. 本仓库 git 身份"
$localName = git config --local --get user.name
$localMail = git config --local --get user.email
if (-not $localName -or -not $localMail) {
  Fail "本仓库未设置 local 身份，会退回全局身份。请执行：git config --local user.name `"TeamA-Dev`" ; git config --local user.email `"teama-dev@users.noreply.github.com`""
} else {
  OK ("local 身份：" + $localName + " <" + $localMail + ">")
}

Section "7. 远端是否私有（仅提示）"
$remote = git config --get remote.origin.url 2>$null
if ($remote) { Warn "已配置 remote：$remote —— 确认在 GitHub 上为 Private" } else { Warn "尚未配置 remote（推送前用 gh repo create --private）" }

Write-Host ""
if ($fail -ne 0) { Write-Host "结果：存在阻断项，不要推送。" -ForegroundColor Red; exit 1 }
Write-Host "结果：全部通过，可以推送。" -ForegroundColor Green
exit 0
