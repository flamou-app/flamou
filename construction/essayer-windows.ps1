# Essaie un installateur sous un vrai Windows, de bout en bout et sans regarder l'écran : installer, ouvrir, une seule copie à la
# fois, installer par-dessus, quitter, désinstaller sans puis avec les données. Sur un PC d'essai seulement : il EFFACE les
# données de Flamou de ce compte, et s'arrête s'il en trouve au départ.
#     powershell -ExecutionPolicy Bypass -File construction\essayer-windows.ps1 Flamou-installation.exe
param([Parameter(Mandatory = $true)][string]$Installateur)
$ErrorActionPreference = 'Stop'
$nom = 'Flamou'
$programme = "$env:LOCALAPPDATA\Programs\$nom"
$donnees = "$env:LOCALAPPDATA\Guilde\donnees"
$cle = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$nom"
$notif = "HKCU:\Software\Classes\AppUserModelId\$nom"
$adresse = 'HKCU:\Software\Classes\flamou'

function Verifier($texte, $vrai) { if ($vrai) { Write-Output "ok   $texte" } else { Write-Output "NON  $texte"; exit 1 } }
function Attendre($secondes, [scriptblock]$quoi) {
    $fin = (Get-Date).AddSeconds($secondes)
    while ((Get-Date) -lt $fin) { if (& $quoi) { return $true }; Start-Sleep -Milliseconds 300 }
    return [bool](& $quoi)
}
function Lances { @(Get-Process -Name $nom -ErrorAction SilentlyContinue).Count }
function Repond {
    try {
        $port = (Get-Content "$donnees\.serveur.json" -Raw | ConvertFrom-Json).port
        return (Invoke-WebRequest "http://127.0.0.1:$port/api/ici" -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200
    } catch { return $false }
}
function Installer { (Start-Process $Installateur -ArgumentList '/S' -Wait -PassThru).ExitCode }
function Desinstaller($options) {
    # Le désinstallateur se recopie ailleurs pour pouvoir s'effacer : on attend qu'il ait fini, pas qu'il ait démarré.
    Start-Process "$programme\desinstaller.exe" -ArgumentList $options -Wait
    Attendre 90 { -not (Test-Path $programme) }
}

if (Test-Path "$env:LOCALAPPDATA\Guilde") { Write-Output "Il y a déjà des données ici : essai refusé."; exit 1 }
Verifier 'installation silencieuse' ((Installer) -eq 0)
Verifier 'programme, menu et bureau' ((Test-Path "$programme\$nom.exe") -and (Test-Path "$([Environment]::GetFolderPath('Programs'))\$nom.lnk") -and (Test-Path "$([Environment]::GetFolderPath('Desktop'))\$nom.lnk"))
Verifier 'inscrit dans Applications' ((Get-ItemProperty $cle).DisplayName -eq $nom)
Verifier 'notifications à son nom, avec leurs boutons' ((Test-Path $notif) -and (Test-Path "$adresse\shell\open\command"))
& "$programme\python\python.exe" -I -X utf8 -c "import guilde.app, guilde.web.serveur, sqlite3, ssl, cryptography, webauthn"
Verifier 'Python embarqué et bibliothèques' ($LASTEXITCODE -eq 0)
$git = "$programme\git\cmd\git.exe"; $depot = "$env:TEMP\flamou-essai-git"
Remove-Item $depot -Recurse -Force -ErrorAction SilentlyContinue
& $git init -q $depot; 'essai' | Set-Content "$depot\a.txt"; & $git -C $depot -c core.safecrlf=false add a.txt
& $git -C $depot -c user.name=essai -c user.email=essai@localhost commit -q -m essai
Verifier 'git embarqué' ($LASTEXITCODE -eq 0 -and (& $git -C $depot log --format=%s) -eq 'essai')
Remove-Item $depot -Recurse -Force

Start-Process "$programme\$nom.exe" -ArgumentList '--discret'
Verifier 'démarre et répond' (Attendre 60 { Repond })
$premiere = @(Get-Process -Name $nom)[0].Id
$seconde = Start-Process "$programme\$nom.exe" -PassThru
Verifier 'une seconde ouverture se ferme seule' ($seconde.WaitForExit(30000))
Verifier 'une seule copie à la fois, la première' ((Lances) -eq 1 -and (Get-Process -Name $nom).Id -eq $premiere -and (Repond))

Verifier 'installation par-dessus, pendant que ça tourne' ((Installer) -eq 0)
Verifier 'rien ne tourne après' ((Lances) -eq 0)
Verifier 'données gardées' (Test-Path "$donnees\guilde.sqlite")
Start-Process "$programme\$nom.exe" -ArgumentList '--discret'
Verifier 'redémarre' (Attendre 60 { Repond })

Verifier 'désinstallation pendant que ça tourne' (Desinstaller '/S')
Verifier 'rien ne tourne' ((Lances) -eq 0)
Verifier 'notifications et leur adresse retirées' (-not ((Test-Path $notif) -or (Test-Path $adresse)))
Verifier 'données encore gardées' (Test-Path "$donnees\guilde.sqlite")
Verifier 'ni menu, ni bureau, ni liste des applications' (-not ((Test-Path "$([Environment]::GetFolderPath('Programs'))\$nom.lnk") -or (Test-Path "$([Environment]::GetFolderPath('Desktop'))\$nom.lnk") -or (Test-Path $cle)))

Verifier 'réinstallation' ((Installer) -eq 0)
Verifier 'désinstallation avec les données' (Desinstaller '/S /TOUT')
Verifier 'plus rien' (Attendre 10 { -not (Test-Path "$env:LOCALAPPDATA\Guilde") })
Write-Output 'Tout est bon.'
