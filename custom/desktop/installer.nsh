; =============================================================================
; ZERON 薪莫愁 — Industrial-Grade Windows NSIS Installer & Uninstaller Hook Layer
;
; Architecture:
;   - Interactive GUI mode: Launches embedded PerMonitorV2 DirectX/WPF frameless
;     Setup & Uninstaller UI (ZeronSetupUI.exe) from byte-offset 0 BEFORE NSIS
;     creates any legacy Win32 #32770 dialog, and streams real-time lifecycle
;     milestones over --zeron-ipc while preserving 100% standard NSIS packaging,
;     .exe.blockmap differential update layout, and UAC split-elevation safety.
;   - Headless / Enterprise IT mode (/S, /D=, /allusers, /currentuser,
;     --no-desktop-shortcut, --no-start-menu-shortcut, --updated): Runs 100%
;     natively with zero GUI dependency.
;   - Supports BOTH lightweight Remote Enterprise Client mode and Local Sidecar
;     Python runtime mode automatically.
; =============================================================================

!define ZERON_SETUP_UI_EXE "${__FILEDIR__}\.cache\installer\ZeronSetupUI.exe"

!ifndef BUILD_UNINSTALLER
Var ZeronFinishDesktopLabel
!endif

!macro zeronEmitIpc PHASE_NAME
  Push $R8
  Push $R9
  ${StdUtils.GetParameter} $R8 "zeron-ipc" ""
  ${If} "$R8" != ""
    ClearErrors
    FileOpen $R9 "$R8" a
    ${IfNot} ${Errors}
      FileSeek $R9 0 END
      FileWrite $R9 "PHASE|${PHASE_NAME}$\r$\n"
      FileClose $R9
    ${EndIf}
  ${EndIf}
  Pop $R9
  Pop $R8
!macroend

!macro zeronDetectWpf OUT_VAR
  StrCpy ${OUT_VAR} "0"
  ${If} ${FileExists} "$WINDIR\Microsoft.NET\Framework64\v4.0.30319\WPF\PresentationFramework.dll"
    StrCpy ${OUT_VAR} "1"
  ${ElseIf} ${FileExists} "$WINDIR\Microsoft.NET\Framework\v4.0.30319\WPF\PresentationFramework.dll"
    StrCpy ${OUT_VAR} "1"
  ${EndIf}
!macroend

!macro customHeader
  !ifndef BUILD_UNINSTALLER
    ShowInstDetails hide
    ReserveFile "${ZERON_SETUP_UI_EXE}"
  !endif
!macroend

!macro preInit
  !ifndef BUILD_UNINSTALLER
    ; Check both NSIS internal Silent flag and explicit /S CLI option
    ${GetParameters} $R0
    ClearErrors
    ${GetOptions} $R0 "/S" $R1
    ${IfNot} ${Errors}
      SetSilent silent
    ${EndIf}

    ${IfNot} ${Silent}
    ${AndIfNot} ${isUpdated}
      !insertmacro zeronDetectWpf $R2
      ${If} $R2 == "1"
        InitPluginsDir
        File "/oname=$PLUGINSDIR\ZeronSetupUI.exe" "${ZERON_SETUP_UI_EXE}"
        !ifdef ESTIMATED_SIZE
          StrCpy $R3 "${ESTIMATED_SIZE}"
        !else
          StrCpy $R3 "388000"
        !endif
        ExecWait '"$PLUGINSDIR\ZeronSetupUI.exe" --mode install --installer "$EXEPATH" --app-guid "${APP_GUID}" --product-name "${PRODUCT_NAME}" --app-filename "${APP_FILENAME}" --exe-name "${APP_EXECUTABLE_FILENAME}" --version "${VERSION}" --estimated-kb "$R3"' $0
        SetErrorLevel $0
        Quit
      ${EndIf}
    ${EndIf}
  !endif
!macroend

!macro customUnInit
  ${IfNot} ${Silent}
  ${AndIfNot} ${isUpdated}
    !insertmacro zeronDetectWpf $R2
    ${If} $R2 == "1"
      ; Release CWD handle on $INSTDIR so the /S _?=$INSTDIR worker can remove $INSTDIR cleanly
      SetOutPath $TEMP
      InitPluginsDir
      File "/oname=$PLUGINSDIR\ZeronSetupUI.exe" "${ZERON_SETUP_UI_EXE}"
      ExecWait '"$PLUGINSDIR\ZeronSetupUI.exe" --mode uninstall --uninstaller "$EXEPATH" --instdir "$INSTDIR" --scope "$installMode" --app-guid "${APP_GUID}" --product-name "${PRODUCT_NAME}" --app-filename "${APP_FILENAME}" --exe-name "${APP_EXECUTABLE_FILENAME}" --version "${VERSION}"' $0
      SetErrorLevel $0
      Quit
    ${EndIf}
  ${EndIf}
!macroend

!macro zeronWriteDesktopShortcut
  CreateShortCut "$newDesktopLink" "$appExe" "" "$appExe" 0 "" "" "${APP_DESCRIPTION}"
  ClearErrors
  WinShell::SetLnkAUMI "$newDesktopLink" "${APP_ID}"
  System::Call 'Shell32::SHChangeNotify(i 0x8000000, i 0, i 0, i 0)'
!macroend

; Fallback Welcome & Finish pages for headless Windows Server Core environments without WPF
!macro customWelcomePage
  !insertmacro MUI_PAGE_WELCOME
!macroend

!macro customFinishPage
  !define MUI_PAGE_CUSTOMFUNCTION_PRE zeronFinishPre
  !define MUI_PAGE_CUSTOMFUNCTION_SHOW zeronFinishShow
  !define MUI_FINISHPAGE_RUN
  !define MUI_FINISHPAGE_RUN_FUNCTION StartApp
  !define MUI_FINISHPAGE_SHOWREADME
  !define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
  !define MUI_FINISHPAGE_SHOWREADME_TEXT "$ZeronFinishDesktopLabel"
  !define MUI_FINISHPAGE_SHOWREADME_FUNCTION zeronFinishCreateShortcut
  !insertmacro MUI_PAGE_FINISH

  Function zeronFinishPre
    IntCmp $LANGUAGE 2052 zeron_fin_zh zeron_fin_en zeron_fin_en
zeron_fin_zh:
    StrCpy $ZeronFinishDesktopLabel "创建桌面快捷方式"
    Goto zeron_fin_done
zeron_fin_en:
    StrCpy $ZeronFinishDesktopLabel "Create a desktop shortcut"
zeron_fin_done:
  FunctionEnd

  Function zeronFinishShow
    ${IfNot} ${isUpdated}
      ${NSD_Check} $mui.FinishPage.ShowReadme
    ${EndIf}
  FunctionEnd

  Function StartApp
    ${If} ${isUpdated}
      StrCpy $1 "--updated"
    ${Else}
      StrCpy $1 ""
    ${EndIf}
    ${StdUtils.ExecShellAsUser} $0 "$launchLink" "open" "$1"
  FunctionEnd

  Function zeronFinishCreateShortcut
    !insertmacro zeronWriteDesktopShortcut
  FunctionEnd
!macroend

; Safe per-install running-process guard (compiled into both Installer and Uninstaller)
!macro customCheckAppRunning
  !insertmacro zeronEmitIpc "check_running"
  Push $0
  Push $1
  Push $2
  ${If} ${FileExists} "$INSTDIR\${APP_EXECUTABLE_FILENAME}"
    StrCpy $0 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    ${IfNot} ${FileExists} "$0"
      StrCpy $0 "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
    ${EndIf}
    ${If} ${FileExists} "$0"
      System::Call 'Kernel32::SetEnvironmentVariable(t "ZERON_INSTALL_EXE", t "$INSTDIR\${APP_EXECUTABLE_FILENAME}")'
      StrCpy $1 0
      ${Do}
        nsExec::Exec `"$0" -NoProfile -NonInteractive -Command "try { $$e = [IO.Path]::GetFullPath([Environment]::GetEnvironmentVariable('ZERON_INSTALL_EXE')); $$hit = $$false; Get-CimInstance Win32_Process | ForEach-Object { if ($$_.ExecutablePath) { try { if ([string]::Equals([IO.Path]::GetFullPath($$_.ExecutablePath), $$e, 'OrdinalIgnoreCase')) { $$hit = $$true } } catch {} } }; if ($$hit) { exit 0 } else { exit 1 } } catch { exit 1 }"`
        Pop $2
        ${If} $2 == 0
          ${If} ${isUpdated}
          ${AndIf} $1 < 60
            IntOp $1 $1 + 1
            Sleep 250
            ${Continue}
          ${EndIf}
          ${IfNot} ${Silent}
            MessageBox MB_OK|MB_ICONINFORMATION "${PRODUCT_NAME} 正在运行，请先退出应用后重试。" /SD IDOK
          ${EndIf}
          SetErrorLevel 2
          Quit
        ${EndIf}
        ${Break}
      ${Loop}
    ${EndIf}
  ${EndIf}
  Pop $2
  Pop $1
  Pop $0
  !insertmacro zeronEmitIpc "extracting"
!macroend

!macro customInstall
  Push $0
  Push $1
  Push $2
  Push $3
  Push $4
  Push $5

  ; 1. Optional Local Sidecar portable Python runtime extraction (when built with -LocalSidecar)
  StrCpy $0 "$INSTDIR\resources\portable"
  ${If} ${FileExists} "$0\portable-version.json"
    !insertmacro zeronEmitIpc "sidecar"
    ClearErrors
    FindFirst $1 $2 "$0\Octop-portable-*.zip"
    ${If} ${Errors}
      MessageBox MB_ICONSTOP "未能找到内置 Python 运行时压缩包（resources\portable）。" /SD IDOK
      Abort
    ${EndIf}
    StrCpy $3 "$INSTDIR\resources\sidecar"
    RMDir /r "$3"
    CreateDirectory "$3"
    StrCpy $4 "$WINDIR\Sysnative\tar.exe"
    ${IfNot} ${FileExists} "$4"
      StrCpy $4 "$WINDIR\System32\tar.exe"
    ${EndIf}
    ${IfNot} ${FileExists} "$4"
      FindClose $1
      MessageBox MB_ICONSTOP "系统缺少 tar.exe，无法展开本地运行时。" /SD IDOK
      Abort
    ${EndIf}
    nsExec::ExecToLog '"$4" -xf "$0\$2" -C "$3" --strip-components=1'
    Pop $5
    FindClose $1
    ${If} "$5" != "0"
    ${OrIfNot} ${FileExists} "$3\launch.py"
    ${OrIfNot} ${FileExists} "$3\runtime\python.exe"
      MessageBox MB_ICONSTOP "未能展开 Python 运行时（resources\sidecar）。" /SD IDOK
      Abort
    ${EndIf}

    ; Bytecode warmup into OCTOP_HOME\pyc
    ReadEnvStr $5 OCTOP_HOME
    ${If} "$5" == ""
      StrCpy $5 "$PROFILE\.octop"
    ${EndIf}
    CreateDirectory "$5\pyc"
    System::Call 'Kernel32::SetEnvironmentVariable(t "PYTHONPYCACHEPREFIX", t "$5\pyc")'
    StrCpy $4 "$3\runtime\python.exe"
    nsExec::ExecToLog '"$4" -m compileall -q -j0 "$3\packages"'
    Pop $4
    System::Call 'Kernel32::SetEnvironmentVariable(t "PYTHONPYCACHEPREFIX", p 0)'
  ${EndIf}

  ; 2. Shortcut customization & system integration
  !insertmacro zeronEmitIpc "shortcuts"

  ${StdUtils.TestParameter} $0 "no-start-menu-shortcut"
  ${If} "$0" == "true"
    ${If} ${FileExists} "$newStartMenuLink"
      WinShell::UninstShortcut "$newStartMenuLink"
      Delete "$newStartMenuLink"
    ${EndIf}
  ${EndIf}

  ${If} ${Silent}
    ${If} ${isNoDesktopShortcut}
      ; If driven by ZeronSetupUI and user unchecked Desktop Shortcut, clean any stale link
      ${StdUtils.GetParameter} $0 "zeron-ipc" ""
      ${If} "$0" != ""
      ${AndIf} ${FileExists} "$newDesktopLink"
        WinShell::UninstShortcut "$newDesktopLink"
        Delete "$newDesktopLink"
      ${EndIf}
    ${ElseIf} ${isUpdated}
      ; Silent auto-update: refresh an existing desktop shortcut without resurrecting a removed one
      ${If} ${FileExists} "$newDesktopLink"
        !insertmacro zeronWriteDesktopShortcut
      ${EndIf}
    ${Else}
      !insertmacro zeronWriteDesktopShortcut
    ${EndIf}
  ${EndIf}

  !insertmacro zeronEmitIpc "done"

  Pop $5
  Pop $4
  Pop $3
  Pop $2
  Pop $1
  Pop $0
!macroend

!macro customUnInstall
  !insertmacro zeronEmitIpc "removing"

  ${If} ${FileExists} "$newDesktopLink"
    WinShell::UninstShortcut "$newDesktopLink"
    Delete "$newDesktopLink"
  ${EndIf}
  ${If} ${FileExists} "$oldDesktopLink"
    WinShell::UninstShortcut "$oldDesktopLink"
    Delete "$oldDesktopLink"
  ${EndIf}
  ${If} ${FileExists} "$DESKTOP\${PRODUCT_NAME}.lnk"
    WinShell::UninstShortcut "$DESKTOP\${PRODUCT_NAME}.lnk"
    Delete "$DESKTOP\${PRODUCT_NAME}.lnk"
  ${EndIf}

  ; Clean auto-start registry value if enabled previously
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${PRODUCT_NAME}"

  ; Clean local sidecar & bytecode cache if present
  ${If} ${FileExists} "$INSTDIR\resources\sidecar"
    RMDir /r "$INSTDIR\resources\sidecar"
  ${EndIf}
  Push $0
  ReadEnvStr $0 OCTOP_HOME
  ${If} "$0" == ""
    StrCpy $0 "$PROFILE\.octop"
  ${EndIf}
  ${If} "$0" != ""
  ${AndIf} ${FileExists} "$0\pyc"
    RMDir /r "$0\pyc"
  ${EndIf}
  Pop $0

  !insertmacro zeronEmitIpc "done"
!macroend
