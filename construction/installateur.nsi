; L'installateur Windows. Fabriqué par construire.py, qui donne PRODUIT, VERSION, CHIFFRES, TAILLE, ARBRE, SORTIE et ICONE.
;
; Sans administrateur : tout va chez l'utilisateur (AppData\Local\Programs). Les données sont ailleurs (AppData\Local\Guilde) et
; l'installateur n'y touche jamais. Installer par-dessus remplace le programme et garde tout le reste.
;
; Mise à jour depuis l'application (guilde/mise_a_jour.py) : /S /MAJ="dossier". L'ancienne version est mise de côté, puis la nouvelle
; s'ouvre. Si elle n'écrit pas « confirmee » dans ce dossier, l'ancienne revient et se rouvre. Rien n'est demandé.
;
; Sans fenêtre : /S. Pour le désinstallateur, /S garde les données ; /S /TOUT les efface aussi.

Unicode true
ManifestDPIAware true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
RequestExecutionLevel user

!include MUI2.nsh
!include LogicLib.nsh
!include FileFunc.nsh
!include WinVer.nsh
!include x64.nsh
!include nsDialogs.nsh

Name "${PRODUIT}"
OutFile "${SORTIE}"
InstallDir "$LOCALAPPDATA\Programs\${PRODUIT}"
BrandingText " "
ShowInstDetails nevershow
ShowUninstDetails nevershow

VIProductVersion "${CHIFFRES}"
VIAddVersionKey "ProductName" "${PRODUIT}"
VIAddVersionKey "FileDescription" "${PRODUIT}"
VIAddVersionKey "CompanyName" "${PRODUIT}"
VIAddVersionKey "LegalCopyright" "${DROITS}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"

!define CLE "Software\Microsoft\Windows\CurrentVersion\Uninstall\${PRODUIT}"
!define PYTHON '"$INSTDIR\python\python.exe" -I -X utf8 -m guilde'
!define WEBVIEW "Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
!define WEBVIEW_LIEN "https://go.microsoft.com/fwlink/p/?LinkId=2124703"

Var Neuve          ; 1 : première installation
Var Case
Var Maj            ; le dossier de la mise à jour ; vide : installation ordinaire
Var MiseDeCote     ; 1 : l'ancienne version est dans .precedente
Var Tout           ; 1 : effacer aussi les données

!define MUI_ICON "${ICONE}"
!define MUI_UNICON "${ICONE}"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${__FILEDIR__}\cote.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "${__FILEDIR__}\cote.bmp"
!define MUI_ABORTWARNING

!define MUI_WELCOMEPAGE_TITLE "$(BienvenueTitre)"
!define MUI_WELCOMEPAGE_TEXT "$(Bienvenue)"
!define MUI_PAGE_CUSTOMFUNCTION_SHOW BoutonInstaller
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "$(FiniTitre)"
!define MUI_FINISHPAGE_TEXT "$(Fini)"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${PRODUIT}.exe"
!define MUI_FINISHPAGE_RUN_TEXT "$(Ouvrir)"
!define MUI_FINISHPAGE_SHOWREADME ""
!define MUI_FINISHPAGE_SHOWREADME_TEXT "$(Raccourci)"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION PoserRaccourci
!define MUI_PAGE_CUSTOMFUNCTION_SHOW CaseRaccourci
!insertmacro MUI_PAGE_FINISH

UninstPage custom un.PageDonnees un.PageDonneesFin
!insertmacro MUI_UNPAGE_INSTFILES

; La première sert à qui n'a aucune des trois.
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "French"
!insertmacro MUI_LANGUAGE "Spanish"

LangString BienvenueTitre ${LANG_ENGLISH} "Install ${PRODUIT}"
LangString BienvenueTitre ${LANG_FRENCH} "Installer ${PRODUIT}"
LangString BienvenueTitre ${LANG_SPANISH} "Instalar ${PRODUIT}"
LangString Bienvenue ${LANG_ENGLISH} "${PRODUIT} installs in your own folder: no administrator password is needed.$\r$\n$\r$\nIf ${PRODUIT} is already here, it is updated and your data is kept."
LangString Bienvenue ${LANG_FRENCH} "${PRODUIT} s'installe dans ton dossier : aucun mot de passe d'administrateur n'est demandé.$\r$\n$\r$\nSi ${PRODUIT} est déjà là, il est mis à jour et tes données sont gardées."
LangString Bienvenue ${LANG_SPANISH} "${PRODUIT} se instala en tu carpeta: no hace falta contraseña de administrador.$\r$\n$\r$\nSi ${PRODUIT} ya está instalado, se actualiza y tus datos se conservan."
LangString FiniTitre ${LANG_ENGLISH} "${PRODUIT} is ready"
LangString FiniTitre ${LANG_FRENCH} "${PRODUIT} est prêt"
LangString FiniTitre ${LANG_SPANISH} "${PRODUIT} está listo"
LangString Fini ${LANG_ENGLISH} "You will find ${PRODUIT} in the Start menu and in Windows search."
LangString Fini ${LANG_FRENCH} "Tu retrouveras ${PRODUIT} dans le menu Démarrer et dans la recherche de Windows."
LangString Fini ${LANG_SPANISH} "Encontrarás ${PRODUIT} en el menú Inicio y en la búsqueda de Windows."
LangString Raccourci ${LANG_ENGLISH} "Put an icon on the desktop"
LangString Raccourci ${LANG_FRENCH} "Poser une icône sur le bureau"
LangString Raccourci ${LANG_SPANISH} "Poner un icono en el escritorio"
LangString Ouvrir ${LANG_ENGLISH} "Open ${PRODUIT}"
LangString Ouvrir ${LANG_FRENCH} "Ouvrir ${PRODUIT}"
LangString Ouvrir ${LANG_SPANISH} "Abrir ${PRODUIT}"
LangString TropVieux ${LANG_ENGLISH} "${PRODUIT} needs Windows 10 or 11, 64-bit."
LangString TropVieux ${LANG_FRENCH} "${PRODUIT} demande Windows 10 ou 11, en 64 bits."
LangString TropVieux ${LANG_SPANISH} "${PRODUIT} necesita Windows 10 u 11, de 64 bits."
LangString EnMarche ${LANG_ENGLISH} "${PRODUIT} is still running. Quit it (icon near the clock), then try again."
LangString EnMarche ${LANG_FRENCH} "${PRODUIT} tourne encore. Quitte-le (icône près de l'horloge), puis réessaie."
LangString EnMarche ${LANG_SPANISH} "${PRODUIT} sigue en marcha. Ciérralo (icono junto al reloj) y vuelve a intentarlo."
LangString Affichage ${LANG_ENGLISH} "Getting Microsoft WebView2 (the window's display)…"
LangString Affichage ${LANG_FRENCH} "Récupère Microsoft WebView2 (l'affichage de la fenêtre)…"
LangString Affichage ${LANG_SPANISH} "Descargando Microsoft WebView2 (la pantalla de la ventana)…"
LangString SansAffichage ${LANG_ENGLISH} "Microsoft WebView2 could not be installed, and ${PRODUIT} needs it to show its window. Open Microsoft's page to get it?"
LangString SansAffichage ${LANG_FRENCH} "Microsoft WebView2 n'a pas pu être installé, et ${PRODUIT} en a besoin pour montrer sa fenêtre. Ouvrir la page de Microsoft pour le récupérer ?"
LangString SansAffichage ${LANG_SPANISH} "No se pudo instalar Microsoft WebView2, y ${PRODUIT} lo necesita para mostrar su ventana. ¿Abrir la página de Microsoft para conseguirlo?"
LangString PartirTitre ${LANG_ENGLISH} "Uninstall ${PRODUIT}"
LangString PartirTitre ${LANG_FRENCH} "Désinstaller ${PRODUIT}"
LangString PartirTitre ${LANG_SPANISH} "Desinstalar ${PRODUIT}"
LangString Partir ${LANG_ENGLISH} "Your conversations, memory and models are kept: if you install ${PRODUIT} again, you get everything back."
LangString Partir ${LANG_FRENCH} "Tes conversations, ta mémoire et tes modèles restent : si tu réinstalles ${PRODUIT}, tu retrouves tout."
LangString Partir ${LANG_SPANISH} "Tus conversaciones, tu memoria y tus modelos se conservan: si vuelves a instalar ${PRODUIT}, lo recuperas todo."
LangString Effacer ${LANG_ENGLISH} "Also erase my data (conversations, memory, agents, models, backups, passwords)"
LangString Effacer ${LANG_FRENCH} "Effacer aussi mes données (conversations, mémoire, agents, modèles, sauvegardes, mots de passe)"
LangString Effacer ${LANG_SPANISH} "Borrar también mis datos (conversaciones, memoria, agentes, modelos, copias, contraseñas)"
LangString Sur ${LANG_ENGLISH} "All your ${PRODUIT} data will be erased, forever. Continue?"
LangString Sur ${LANG_FRENCH} "Toutes tes données ${PRODUIT} vont être effacées, pour toujours. Continuer ?"
LangString Sur ${LANG_SPANISH} "Todos tus datos de ${PRODUIT} se borrarán para siempre. ¿Continuar?"

; --- commun ----------------------------------------------------------------------------------------

; Seulement ce que l'installateur a posé, nom par nom : un dossier ajouté là par quelqu'un reste.
!macro RetirerProgramme
  RMDir /r "$INSTDIR\guilde"
  RMDir /r "$INSTDIR\extension"
  RMDir /r "$INSTDIR\bibliotheques"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\git"
  RMDir /r "$INSTDIR\licences"
  Delete "$INSTDIR\WebView2Loader.dll"
  Delete "$INSTDIR\paquet.json"
!macroend

; La fenêtre se ferme juste après Guilde : on lui laisse dix secondes pour lâcher son fichier. $R0 : 1 si c'est libre.
!macro AttendreLaFenetre
  StrCpy $R0 0
  ${For} $R1 1 40
    ${IfNot} ${FileExists} "$INSTDIR\${PRODUIT}.exe"
      StrCpy $R0 1
      ${Break}
    ${EndIf}
    ClearErrors
    FileOpen $R2 "$INSTDIR\${PRODUIT}.exe" a
    ${IfNot} ${Errors}
      FileClose $R2
      StrCpy $R0 1
      ${Break}
    ${EndIf}
    Sleep 250
  ${Next}
!macroend

; --- mise à jour depuis l'application --------------------------------------------------------------------

!define AVANT "$INSTDIR\.precedente"
!define DELAI 1200                         ; en demi-secondes

; $R3 : 0 si tout a bougé. Un antivirus ou un programme qui finit tient parfois un fichier : on insiste.
!macro Deplacer DE VERS NOM
  ${If} $R3 == 0
  ${AndIf} ${FileExists} "${DE}\${NOM}"
    StrCpy $R3 1
    ${For} $R4 1 60
      ClearErrors
      Rename "${DE}\${NOM}" "${VERS}\${NOM}"
      ${IfNot} ${Errors}
        StrCpy $R3 0
        ${Break}
      ${EndIf}
      Sleep 500
    ${Next}
  ${EndIf}
!macroend
!macro DeplacerProgramme DE VERS
  StrCpy $R3 0
  !insertmacro Deplacer "${DE}" "${VERS}" "guilde"
  !insertmacro Deplacer "${DE}" "${VERS}" "extension"
  !insertmacro Deplacer "${DE}" "${VERS}" "bibliotheques"
  !insertmacro Deplacer "${DE}" "${VERS}" "python"
  !insertmacro Deplacer "${DE}" "${VERS}" "git"
  !insertmacro Deplacer "${DE}" "${VERS}" "licences"
  !insertmacro Deplacer "${DE}" "${VERS}" "WebView2Loader.dll"
  !insertmacro Deplacer "${DE}" "${VERS}" "${PRODUIT}.exe"
  !insertmacro Deplacer "${DE}" "${VERS}" "paquet.json"
!macroend

!macro Echanger NOM
  ${If} ${FileExists} "${AVANT}\${NOM}"
    StrCpy $R3 0
    !insertmacro Deplacer "$INSTDIR" "$INSTDIR\.ratee" "${NOM}"
    StrCpy $R3 0
    !insertmacro Deplacer "${AVANT}" "$INSTDIR" "${NOM}"
  ${EndIf}
!macroend

; L'ancienne version revient à sa place et se rouvre.
Function Revenir
  SetOutPath "$TEMP"
  ${If} $MiseDeCote == 1
    StrCpy $MiseDeCote 0
    CreateDirectory "$INSTDIR\.ratee"
    ; Ce qui n'avait pas encore été mis de côté est resté en place : seul ce qui a un double part.
    !insertmacro Echanger "guilde"
    !insertmacro Echanger "extension"
    !insertmacro Echanger "bibliotheques"
    !insertmacro Echanger "python"
    !insertmacro Echanger "git"
    !insertmacro Echanger "licences"
    !insertmacro Echanger "WebView2Loader.dll"
    !insertmacro Echanger "${PRODUIT}.exe"
    !insertmacro Echanger "paquet.json"
    RMDir /r "$INSTDIR\.ratee"
    RMDir "${AVANT}"
    ReadRegStr $0 HKCU "${CLE}" "VersionPrecedente"
    ${If} $0 != ""
      WriteRegStr HKCU "${CLE}" "DisplayVersion" "$0"
    ${EndIf}
  ${EndIf}
  DeleteRegValue HKCU "${CLE}" "VersionPrecedente"
  Exec '"$INSTDIR\${PRODUIT}.exe"'
FunctionEnd

Function .onInstFailed
  ${If} $Maj != ""
    Call Revenir
  ${EndIf}
FunctionEnd

; La nouvelle version s'ouvre. Elle a dix minutes pour s'afficher et dire qu'elle marche.
Function OuvrirEtVerifier
  Delete "$Maj\confirmee"
  Delete "$Maj\echec"
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\${PRODUIT}.exe"'
  StrCpy $R5 0
  ${For} $R4 1 ${DELAI}
    Sleep 500
    ${If} ${FileExists} "$Maj\confirmee"
      StrCpy $R5 1
      ${Break}
    ${EndIf}
    ${If} ${FileExists} "$Maj\echec"
      ${Break}
    ${EndIf}
  ${Next}
  ${If} $R5 == 1
    RMDir /r "${AVANT}"
    DeleteRegValue HKCU "${CLE}" "VersionPrecedente"
    Return
  ${EndIf}
  nsExec::Exec '"$SYSDIR\taskkill.exe" /F /T /IM "${PRODUIT}.exe"'
  Pop $0
  Sleep 1500
  Call Revenir
  SetErrorLevel 3
FunctionEnd

; --- installer ---------------------------------------------------------------------------------------

Function .onInit
  ${IfNot} ${AtLeastWin10}
  ${OrIfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "$(TropVieux)" /SD IDOK
    Abort
  ${EndIf}
  StrCpy $MiseDeCote 0
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/MAJ=" $Maj
  ${If} ${Errors}
    StrCpy $Maj ""
  ${EndIf}
FunctionEnd

Function BoutonInstaller
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:$(^InstallBtn)"
FunctionEnd

Function PoserRaccourci
  SetShellVarContext current
  CreateShortCut "$DESKTOP\${PRODUIT}.lnk" "$INSTDIR\${PRODUIT}.exe"
FunctionEnd

; Déjà installé : l'utilisateur a pu enlever l'icône de son bureau, la case n'est donc plus cochée d'avance.
Function CaseRaccourci
  ${If} $Neuve == 0
    ${NSD_Uncheck} $mui.FinishPage.ShowReadme
  ${EndIf}
FunctionEnd

Function WebView
  ReadRegStr $0 HKLM "SOFTWARE\${WEBVIEW}" "pv"
  ${If} $0 == ""
  ${OrIf} $0 == "0.0.0.0"
    ReadRegStr $0 HKCU "Software\${WEBVIEW}" "pv"
  ${EndIf}
  ${If} $0 != ""
  ${AndIf} $0 != "0.0.0.0"
    Return
  ${EndIf}
  DetailPrint "$(Affichage)"
  InitPluginsDir
  nsExec::Exec '"$SYSDIR\curl.exe" -fsSL --proto "=https" --retry 2 -o "$PLUGINSDIR\webview2.exe" "${WEBVIEW_LIEN}"'
  Pop $0
  ${If} $0 == 0
    ExecWait '"$PLUGINSDIR\webview2.exe" /silent /install' $0
  ${EndIf}
  ${If} $0 != 0
    MessageBox MB_YESNO|MB_ICONEXCLAMATION "$(SansAffichage)" /SD IDNO IDNO +2
    ExecShell "open" "${WEBVIEW_LIEN}"
  ${EndIf}
FunctionEnd

Section
  SetShellVarContext current
  StrCpy $Neuve 1
  ${If} ${FileExists} "$INSTDIR\paquet.json"
    StrCpy $Neuve 0
    encore:
    nsExec::Exec '${PYTHON} application --quitter'
    Pop $0
    !insertmacro AttendreLaFenetre
    ${If} $0 == 1                         ; autre chose que 0 ou 1 : l'ancien programme est abîmé, on le remplace
    ${OrIf} $R0 == 0
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(EnMarche)" /SD IDCANCEL IDRETRY encore
      SetErrorLevel 2
      Abort "$(EnMarche)"
    ${EndIf}
    ${If} $Maj == ""
      !insertmacro RetirerProgramme
      RMDir /r "${AVANT}"                 ; reste d'une mise à jour coupée net
    ${Else}
      RMDir /r "${AVANT}"
      CreateDirectory "${AVANT}"
      ReadRegStr $0 HKCU "${CLE}" "DisplayVersion"
      WriteRegStr HKCU "${CLE}" "VersionPrecedente" "$0"
      StrCpy $MiseDeCote 1
      !insertmacro DeplacerProgramme "$INSTDIR" "${AVANT}"
      ${If} $R3 != 0
        SetErrorLevel 2
        Abort
      ${EndIf}
    ${EndIf}
  ${EndIf}

  SetOutPath "$INSTDIR"
  File /r "${ARBRE}/*"
  Call WebView

  CreateShortCut "$SMPROGRAMS\${PRODUIT}.lnk" "$INSTDIR\${PRODUIT}.exe"
  ${If} $Neuve == 1                       ; avec la fenêtre, c'est la case de la dernière page qui décide
  ${AndIf} ${Silent}
    Call PoserRaccourci
  ${EndIf}

  WriteUninstaller "$INSTDIR\desinstaller.exe"
  WriteRegStr HKCU "${CLE}" "DisplayName" "${PRODUIT}"
  WriteRegStr HKCU "${CLE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLE}" "Publisher" "${PRODUIT}"
  WriteRegStr HKCU "${CLE}" "DisplayIcon" "$INSTDIR\${PRODUIT}.exe"
  WriteRegStr HKCU "${CLE}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CLE}" "UninstallString" '"$INSTDIR\desinstaller.exe"'
  WriteRegStr HKCU "${CLE}" "QuietUninstallString" '"$INSTDIR\desinstaller.exe" /S'
  WriteRegDWORD HKCU "${CLE}" "EstimatedSize" ${TAILLE}
  WriteRegDWORD HKCU "${CLE}" "NoModify" 1
  WriteRegDWORD HKCU "${CLE}" "NoRepair" 1
  ; Les notifications portent le nom de Flamou, et leurs boutons lui reviennent (guilde/notification_pc.py).
  WriteRegStr HKCU "Software\Classes\AppUserModelId\${PRODUIT}" "DisplayName" "${PRODUIT}"
  WriteRegStr HKCU "Software\Classes\AppUserModelId\${PRODUIT}" "IconUri" "$INSTDIR\guilde\web\statique\icone-192.png"
  WriteRegStr HKCU "Software\Classes\flamou" "" "URL:${PRODUIT}"
  WriteRegStr HKCU "Software\Classes\flamou" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\flamou\shell\open\command" "" '"$INSTDIR\${PRODUIT}.exe" --notification "%1"'
  ${If} $Maj != ""
    Call OuvrirEtVerifier
  ${EndIf}
SectionEnd

; --- désinstaller --------------------------------------------------------------------------------------

Function un.onInit
  StrCpy $Tout 0
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/TOUT" $1
  ${IfNot} ${Errors}
    StrCpy $Tout 1
  ${EndIf}
FunctionEnd

Function un.PageDonnees
  !insertmacro MUI_HEADER_TEXT "$(PartirTitre)" ""
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 4u 100% 30u "$(Partir)"
  Pop $0
  ${NSD_CreateCheckbox} 0 44u 100% 22u "$(Effacer)"
  Pop $Case
  ${NSD_AddStyle} $Case ${BS_MULTILINE}
  nsDialogs::Show
FunctionEnd

Function un.PageDonneesFin
  ${NSD_GetState} $Case $Tout
  ${If} $Tout == ${BST_CHECKED}
    MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 "$(Sur)" IDYES +2
    Abort
  ${EndIf}
FunctionEnd

Section "Uninstall"
  SetShellVarContext current
  ${IfNot} ${FileExists} "$INSTDIR\paquet.json"
    Abort
  ${EndIf}
  StrCpy $1 ""
  ${If} $Tout == 1
    StrCpy $1 " --tout"
  ${EndIf}
  encore:
  nsExec::Exec '${PYTHON} desinstaller$1'          ; arrête Flamou, retire le démarrage avec le PC, et les données si demandé
  Pop $0
  !insertmacro AttendreLaFenetre
  ${If} $0 == 1
  ${OrIf} $R0 == 0
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(EnMarche)" /SD IDCANCEL IDRETRY encore
    SetErrorLevel 2
    Abort "$(EnMarche)"
  ${EndIf}
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${PRODUIT}"
  Delete "$SMPROGRAMS\${PRODUIT}.lnk"
  Delete "$DESKTOP\${PRODUIT}.lnk"
  !insertmacro RetirerProgramme
  RMDir /r "$INSTDIR\.precedente"
  RMDir /r "$INSTDIR\.ratee"
  Delete "$INSTDIR\${PRODUIT}.exe"
  Delete "$INSTDIR\desinstaller.exe"
  DeleteRegKey HKCU "${CLE}"
  DeleteRegKey HKCU "Software\Classes\AppUserModelId\${PRODUIT}"
  DeleteRegKey HKCU "Software\Classes\flamou"
  SetOutPath "$TEMP"
  RMDir "$INSTDIR"                                 ; seulement s'il est vide
SectionEnd
