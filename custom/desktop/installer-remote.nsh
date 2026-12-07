; ZERON 薪莫愁 — Thin Enterprise Client NSIS macro (no local Python sidecar).
; Connects directly to the centralized ZERON 薪莫愁 business platform server.

!macro customInstall
  ${If} ${Silent}
  ${AndIfNot} ${isNoDesktopShortcut}
    CreateShortCut "$DESKTOP\${PRODUCT_NAME}.lnk" "$INSTDIR\${APP_EXECUTABLE_FILENAME}" "" "$INSTDIR\${APP_EXECUTABLE_FILENAME}" 0 "" "" "${APP_DESCRIPTION}"
  ${EndIf}
!macroend

!macro customUnInstall
  IfFileExists "$DESKTOP\${PRODUCT_NAME}.lnk" 0 zeron_un_done
    Delete "$DESKTOP\${PRODUCT_NAME}.lnk"
zeron_un_done:
!macroend
