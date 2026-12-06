# StampMaker の AtelIer 拡張を、拡張の置き場へ入れる
# 置き場: C:\ProgramData\AtelIer\extensions\StampMaker\（本体の load_dropins が読む）
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dst = Join-Path $env:ProgramData "AtelIer\extensions\StampMaker"
New-Item -ItemType Directory -Force $dst | Out-Null
# 旧版で存在したファイルが置き場に残り続けないよう、パッケージの中身は入れ替える
$pkgDst = Join-Path $dst "stamp_maker"
if (Test-Path $pkgDst) { Remove-Item $pkgDst -Recurse -Force }
Copy-Item (Join-Path $PSScriptRoot "*") $dst -Recurse -Force
Copy-Item (Join-Path $root "stamp_core.py") $dst -Force
# 配置後の検証: 必要なファイルが揃っていなければ成功と言わない
foreach ($name in @("extension.json", "stamp_core.py", "stamp_maker\extension.py")) {
    if (-not (Test-Path (Join-Path $dst $name))) {
        throw "配置に失敗しました: $name が $dst にありません"
    }
}
Write-Host "StampMaker 拡張を $dst に入れました。AtelIer を起動すると「スタンプデザイン」のメニューが出ます。"
