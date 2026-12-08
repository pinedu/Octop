using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;
using Microsoft.Win32;

namespace Zeron.SetupUI
{
    internal enum SetupMode
    {
        Install,
        Uninstall
    }

    internal enum ViewStage
    {
        Ready,
        Progress,
        Complete
    }

    internal sealed class SetupArgs
    {
        public SetupMode Mode = SetupMode.Install;
        public string InstallerExe = "";
        public string UninstallerExe = "";
        public string InstDir = "";
        public string Scope = "CurrentUser";
        public string AppGuid = "";
        public string ProductName = "ZERON \u85AA\u83AB\u6101";
        public string AppFilename = "zeron-xinmouchou";
        public string PackageSlug = "zeron-xinmouchou";
        public string ExeName = "ZERON \u85AA\u83AB\u6101.exe";
        public string Version = "1.0.3";
        public long EstimatedKb = 380 * 1024;
        public bool HasSidecar = false;
        public string SelfTestScreenshotDir = "";

        public static SetupArgs Parse(string[] argv)
        {
            SetupArgs a = new SetupArgs();
            for (int i = 0; i < argv.Length; i++)
            {
                string arg = argv[i] ?? "";
                string next = (i + 1 < argv.Length) ? (argv[i + 1] ?? "") : "";
                if (arg == "--mode" && i + 1 < argv.Length)
                {
                    i++;
                    if (string.Equals(next, "uninstall", StringComparison.OrdinalIgnoreCase))
                    {
                        a.Mode = SetupMode.Uninstall;
                    }
                }
                else if (arg == "--installer" && i + 1 < argv.Length) { a.InstallerExe = next; i++; }
                else if (arg == "--uninstaller" && i + 1 < argv.Length) { a.UninstallerExe = next; i++; }
                else if (arg == "--instdir" && i + 1 < argv.Length) { a.InstDir = next; i++; }
                else if (arg == "--scope" && i + 1 < argv.Length) { a.Scope = next; i++; }
                else if (arg == "--app-guid" && i + 1 < argv.Length) { a.AppGuid = next; i++; }
                else if (arg == "--product-name" && i + 1 < argv.Length) { a.ProductName = next; i++; }
                else if (arg == "--app-filename" && i + 1 < argv.Length) { a.AppFilename = next; i++; }
                else if (arg == "--package-slug" && i + 1 < argv.Length) { a.PackageSlug = next; i++; }
                else if (arg == "--exe-name" && i + 1 < argv.Length) { a.ExeName = next; i++; }
                else if (arg == "--version" && i + 1 < argv.Length) { a.Version = next; i++; }
                else if (arg == "--estimated-kb" && i + 1 < argv.Length)
                {
                    i++;
                    long kb;
                    if (long.TryParse(next, out kb) && kb > 1024)
                    {
                        a.EstimatedKb = kb;
                    }
                }
                else if (arg == "--has-sidecar") { a.HasSidecar = true; }
                else if (arg == "--self-test-screenshots" && i + 1 < argv.Length) { a.SelfTestScreenshotDir = next; i++; }
            }
            return a;
        }
    }

    internal sealed class ThemePalette
    {
        public bool IsDark;
        public Color CardBgTop;
        public Color CardBgBottom;
        public Color CardBorder;
        public Color TopSpecular;
        public Color PanelBg;
        public Color PanelBorder;
        public Color InputBg;
        public Color InputBorder;
        public Color SegmentTrackBg;
        public Color SegmentActiveBg;
        public Color SegmentActiveBorder;
        public Color TextPrimary;
        public Color TextSecondary;
        public Color TextMuted;
        public Color Accent;
        public Color AccentHover;
        public Color AccentSoftBg;
        public Color AccentSoftBorder;
        public Color AccentText;
        public Color GoldAccent;
        public Color GoldSoftBg;
        public Color Success;
        public Color SuccessSoftBg;
        public Color SuccessSoftBorder;
        public Color WarningBg;
        public Color WarningBorder;
        public Color WarningText;
        public Color Danger;
        public Color DangerHover;
        public Color GhostHoverBg;
        public Color TrackBg;

        public static ThemePalette Create(bool dark)
        {
            ThemePalette p = new ThemePalette();
            p.IsDark = dark;
            if (dark)
            {
                p.CardBgTop = FromRgb(0x11, 0x18, 0x27);
                p.CardBgBottom = FromRgb(0x0C, 0x11, 0x1D);
                p.CardBorder = FromArgb(0x44, 0x94, 0xA3, 0xB8);
                p.TopSpecular = FromArgb(0x30, 0x91, 0xCA, 0xFF);
                p.PanelBg = FromArgb(0xCC, 0x15, 0x1E, 0x30);
                p.PanelBorder = FromArgb(0x30, 0x94, 0xA3, 0xB8);
                p.InputBg = FromRgb(0x0D, 0x13, 0x20);
                p.InputBorder = FromArgb(0x3D, 0x94, 0xA3, 0xB8);
                p.SegmentTrackBg = FromRgb(0x0D, 0x13, 0x20);
                p.SegmentActiveBg = FromRgb(0x1B, 0x28, 0x40);
                p.SegmentActiveBorder = FromArgb(0x88, 0x40, 0x96, 0xFF);
                p.TextPrimary = FromRgb(0xF8, 0xFA, 0xFC);
                p.TextSecondary = FromRgb(0x94, 0xA3, 0xB8);
                p.TextMuted = FromRgb(0x64, 0x74, 0x8B);
                p.Accent = FromRgb(0x16, 0x77, 0xFF);
                p.AccentHover = FromRgb(0x40, 0x96, 0xFF);
                p.AccentSoftBg = FromArgb(0x28, 0x40, 0x96, 0xFF);
                p.AccentSoftBorder = FromArgb(0x52, 0x40, 0x96, 0xFF);
                p.AccentText = FromRgb(0x69, 0xB1, 0xFF);
                p.GoldAccent = FromRgb(0xFB, 0xBF, 0x24);
                p.GoldSoftBg = FromArgb(0x22, 0xFB, 0xBF, 0x24);
                p.Success = FromRgb(0x22, 0xC5, 0x5E);
                p.SuccessSoftBg = FromArgb(0x22, 0x22, 0xC5, 0x5E);
                p.SuccessSoftBorder = FromArgb(0x55, 0x22, 0xC5, 0x5E);
                p.WarningBg = FromArgb(0x24, 0xF5, 0x9E, 0x0B);
                p.WarningBorder = FromArgb(0x66, 0xF5, 0x9E, 0x0B);
                p.WarningText = FromRgb(0xFD, 0xE6, 0x8A);
                p.Danger = FromRgb(0xEF, 0x44, 0x44);
                p.DangerHover = FromRgb(0xF8, 0x71, 0x71);
                p.GhostHoverBg = FromArgb(0x1E, 0xFF, 0xFF, 0xFF);
                p.TrackBg = FromArgb(0x2E, 0x94, 0xA3, 0xB8);
            }
            else
            {
                p.CardBgTop = FromRgb(0xFB, 0xFD, 0xFF);
                p.CardBgBottom = FromRgb(0xFF, 0xFF, 0xFF);
                p.CardBorder = FromRgb(0xDC, 0xE4, 0xF0);
                p.TopSpecular = FromArgb(0xCC, 0xFF, 0xFF, 0xFF);
                p.PanelBg = FromRgb(0xF5, 0xF8, 0xFD);
                p.PanelBorder = FromRgb(0xE3, 0xEA, 0xF4);
                p.InputBg = FromRgb(0xFF, 0xFF, 0xFF);
                p.InputBorder = FromRgb(0xD4, 0xDE, 0xEC);
                p.SegmentTrackBg = FromRgb(0xEA, 0xF0, 0xF8);
                p.SegmentActiveBg = FromRgb(0xFF, 0xFF, 0xFF);
                p.SegmentActiveBorder = FromArgb(0x66, 0x16, 0x77, 0xFF);
                p.TextPrimary = FromRgb(0x0F, 0x17, 0x2A);
                p.TextSecondary = FromRgb(0x47, 0x55, 0x69);
                p.TextMuted = FromRgb(0x64, 0x74, 0x8B);
                p.Accent = FromRgb(0x16, 0x77, 0xFF);
                p.AccentHover = FromRgb(0x2B, 0x85, 0xFF);
                p.AccentSoftBg = FromArgb(0x18, 0x16, 0x77, 0xFF);
                p.AccentSoftBorder = FromArgb(0x38, 0x16, 0x77, 0xFF);
                p.AccentText = FromRgb(0x09, 0x58, 0xD9);
                p.GoldAccent = FromRgb(0xF5, 0x9E, 0x0B);
                p.GoldSoftBg = FromArgb(0x1E, 0xF5, 0x9E, 0x0B);
                p.Success = FromRgb(0x16, 0xA3, 0x4A);
                p.SuccessSoftBg = FromArgb(0x18, 0x16, 0xA3, 0x4A);
                p.SuccessSoftBorder = FromArgb(0x44, 0x16, 0xA3, 0x4A);
                p.WarningBg = FromRgb(0xFF, 0xFB, 0xEB);
                p.WarningBorder = FromRgb(0xFC, 0xD3, 0x4D);
                p.WarningText = FromRgb(0xB4, 0x53, 0x09);
                p.Danger = FromRgb(0xE1, 0x1D, 0x48);
                p.DangerHover = FromRgb(0xF4, 0x3F, 0x5E);
                p.GhostHoverBg = FromArgb(0x12, 0x0F, 0x17, 0x2A);
                p.TrackBg = FromRgb(0xE2, 0xE8, 0xF0);
            }
            return p;
        }

        private static Color FromRgb(byte r, byte g, byte b)
        {
            return Color.FromRgb(r, g, b);
        }

        private static Color FromArgb(byte a, byte r, byte g, byte b)
        {
            return Color.FromArgb(a, r, g, b);
        }
    }

    internal static class NativeFolderPicker
    {
        private const uint FOS_PICKFOLDERS = 0x00000020;
        private const uint FOS_FORCEFILESYSTEM = 0x00000040;
        private const uint FOS_NOREADONLYRETURN = 0x00008000;
        private const uint SIGDN_FILESYSPATH = 0x80058000;

        [ComImport]
        [Guid("DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7")]
        private class FileOpenDialogRCW { }

        [ComImport]
        [Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE")]
        [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IShellItem
        {
            void BindToHandler(IntPtr pbc, [MarshalAs(UnmanagedType.LPStruct)] Guid bhid, [MarshalAs(UnmanagedType.LPStruct)] Guid riid, out IntPtr ppv);
            void GetParent(out IShellItem ppsi);
            void GetDisplayName(uint sigdnName, [MarshalAs(UnmanagedType.LPWStr)] out string ppszName);
            void GetAttributes(uint sfgaoMask, out uint psfgaoAttribs);
            void Compare(IShellItem psi, uint hint, out int piOrder);
        }

        [ComImport]
        [Guid("d57c7288-d4ad-4768-be02-9d969532d960")]
        [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        private interface IFileOpenDialog
        {
            [PreserveSig] int Show(IntPtr parent);
            void SetFileTypes(uint cFileTypes, IntPtr rgFilterSpec);
            void SetFileTypeIndex(uint iFileType);
            void GetFileTypeIndex(out uint piFileType);
            void Advise(IntPtr pfde, out uint pdwCookie);
            void Unadvise(uint dwCookie);
            void SetOptions(uint fos);
            void GetOptions(out uint pfos);
            void SetDefaultFolder(IShellItem psi);
            void SetFolder(IShellItem psi);
            void GetFolder(out IShellItem ppsi);
            void GetCurrentSelection(out IShellItem ppsi);
            void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string pszName);
            void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string pszName);
            void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string pszTitle);
            void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string pszText);
            void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string pszLabel);
            void GetResult(out IShellItem ppsi);
        }

        [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = true)]
        private static extern int SHCreateItemFromParsingName(
            [MarshalAs(UnmanagedType.LPWStr)] string pszPath,
            IntPtr pbc,
            [MarshalAs(UnmanagedType.LPStruct)] Guid riid,
            out IShellItem ppv);

        public static string PickFolder(IntPtr ownerHwnd, string initialFolder, string title)
        {
            IFileOpenDialog dlg = null;
            try
            {
                dlg = (IFileOpenDialog)(new FileOpenDialogRCW());
                uint opts;
                dlg.GetOptions(out opts);
                dlg.SetOptions(opts | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_NOREADONLYRETURN);
                if (!string.IsNullOrEmpty(title))
                {
                    dlg.SetTitle(title);
                }
                string probe = initialFolder;
                while (!string.IsNullOrEmpty(probe) && !Directory.Exists(probe))
                {
                    probe = System.IO.Path.GetDirectoryName(probe);
                }
                if (!string.IsNullOrEmpty(probe) && Directory.Exists(probe))
                {
                    IShellItem folderItem;
                    int hrFolder = SHCreateItemFromParsingName(
                        probe,
                        IntPtr.Zero,
                        typeof(IShellItem).GUID,
                        out folderItem);
                    if (hrFolder == 0 && folderItem != null)
                    {
                        dlg.SetFolder(folderItem);
                    }
                }
                int hr = dlg.Show(ownerHwnd);
                if (hr != 0)
                {
                    return null;
                }
                IShellItem result;
                dlg.GetResult(out result);
                if (result == null)
                {
                    return null;
                }
                string selected;
                result.GetDisplayName(SIGDN_FILESYSPATH, out selected);
                return selected;
            }
            catch
            {
                return null;
            }
            finally
            {
                if (dlg != null)
                {
                    Marshal.ReleaseComObject(dlg);
                }
            }
        }
    }

    internal sealed class ModernCheckbox : Border
    {
        private readonly Border _box;
        private readonly System.Windows.Shapes.Path _tick;
        private readonly TextBlock _label;
        private bool _isChecked;
        private bool _isHovered;
        private ThemePalette _palette;
        public event EventHandler CheckedChanged;

        public bool IsChecked
        {
            get { return _isChecked; }
            set
            {
                if (_isChecked != value)
                {
                    _isChecked = value;
                    RefreshVisual();
                    if (CheckedChanged != null)
                    {
                        CheckedChanged(this, EventArgs.Empty);
                    }
                }
            }
        }

        public string Text
        {
            get { return _label.Text; }
            set { _label.Text = value; }
        }

        public ModernCheckbox(bool initialChecked)
        {
            _isChecked = initialChecked;
            Cursor = Cursors.Hand;
            CornerRadius = new CornerRadius(6);
            Padding = new Thickness(4, 4, 8, 4);
            Background = Brushes.Transparent;

            StackPanel row = new StackPanel();
            row.Orientation = Orientation.Horizontal;
            row.VerticalAlignment = VerticalAlignment.Center;

            _box = new Border();
            _box.Width = 17;
            _box.Height = 17;
            _box.CornerRadius = new CornerRadius(5);
            _box.BorderThickness = new Thickness(1.4);
            _box.VerticalAlignment = VerticalAlignment.Center;

            _tick = new System.Windows.Shapes.Path();
            _tick.Data = Geometry.Parse("M 3.5,8.6 L 6.8,11.9 L 13.4,4.9");
            _tick.Stroke = Brushes.White;
            _tick.StrokeThickness = 1.9;
            _tick.StrokeStartLineCap = PenLineCap.Round;
            _tick.StrokeEndLineCap = PenLineCap.Round;
            _tick.StrokeLineJoin = PenLineJoin.Round;
            _box.Child = _tick;

            _label = new TextBlock();
            _label.FontSize = 12.5;
            _label.Margin = new Thickness(7, 0, 0, 0);
            _label.VerticalAlignment = VerticalAlignment.Center;

            row.Children.Add(_box);
            row.Children.Add(_label);
            Child = row;

            MouseEnter += delegate { _isHovered = true; RefreshVisual(); };
            MouseLeave += delegate { _isHovered = false; RefreshVisual(); };
            MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                IsChecked = !_isChecked;
                e.Handled = true;
            };
        }

        public void ApplyTheme(ThemePalette palette)
        {
            _palette = palette;
            RefreshVisual();
        }

        private void RefreshVisual()
        {
            if (_palette == null) return;
            Background = _isHovered ? new SolidColorBrush(_palette.GhostHoverBg) : Brushes.Transparent;
            _label.Foreground = new SolidColorBrush(_palette.TextPrimary);
            if (_isChecked)
            {
                _box.Background = new SolidColorBrush(_palette.Accent);
                _box.BorderBrush = new SolidColorBrush(_palette.Accent);
                _tick.Visibility = Visibility.Visible;
            }
            else
            {
                _box.Background = new SolidColorBrush(_palette.InputBg);
                _box.BorderBrush = new SolidColorBrush(_isHovered ? _palette.AccentHover : _palette.InputBorder);
                _tick.Visibility = Visibility.Collapsed;
            }
        }
    }

    internal sealed class SetupWindow : Window
    {
        private readonly SetupArgs _args;
        private readonly FontFamily _uiFont;
        private bool _isZh;
        private bool _isDark;
        private bool _isAdmin;
        private bool _isAllUsers;
        private bool _hasExistingPerUser;
        private bool _hasExistingPerMachine;
        private string _existingPerUserDir = "";
        private string _existingPerMachineDir = "";
        private bool _userEditedPath;
        private bool _drawerOpen;
        private bool _workerRunning;
        private ViewStage _stage = ViewStage.Ready;
        private ThemePalette _palette;

        // Chrome & Decorative layers
        private Border _cardBorder;
        private DropShadowEffect _cardShadow;
        private Ellipse _glowSapphire;
        private Ellipse _glowGold;
        private Border _topHairline;
        private TextBlock _topBrandText;
        private Border _topModePill;
        private TextBlock _topModeText;
        private Border _langBtn;
        private TextBlock _langBtnText;
        private Border _themeBtn;
        private System.Windows.Shapes.Path _themeIcon;
        private Border _minBtn;
        private System.Windows.Shapes.Path _minIcon;
        private Border _closeBtn;
        private System.Windows.Shapes.Path _closeIcon;

        // Views
        private StackPanel _readyPanel;
        private StackPanel _progressPanel;
        private StackPanel _completePanel;

        // Ready view elements
        private Border _heroIconShell;
        private TextBlock _heroTitle;
        private TextBlock _heroSubtitle;
        private Border _versionPill;
        private TextBlock _versionPillText;
        private Border _upgradeBanner;
        private TextBlock _upgradeBannerText;
        private Border _warningBanner;
        private TextBlock _warningText;
        private Border _closeRunningAppBtn;
        private TextBlock _closeRunningAppBtnText;

        private Border _primaryBtn;
        private System.Windows.Shapes.Path _primaryBtnShield;
        private TextBlock _primaryBtnText;
        private Border _cancelUninstBtn;
        private TextBlock _cancelUninstBtnText;

        // Uninstall specific card on Ready
        private Border _uninstInfoCard;
        private TextBlock _uninstPathLabel;
        private TextBlock _uninstPathValue;
        private ModernCheckbox _deleteAppDataCheck;
        private TextBlock _deleteAppDataHint;

        // Install options drawer trigger & drawer
        private Border _drawerToggleBtn;
        private TextBlock _drawerToggleText;
        private TextBlock _drawerSummaryHint;
        private System.Windows.Shapes.Path _drawerChevron;
        private Border _optionsDrawer;
        private TextBlock _locLabel;
        private TextBlock _diskSpaceText;
        private Border _pathInputShell;
        private TextBox _pathTextBox;
        private Border _browseBtn;
        private TextBlock _browseBtnText;
        private TextBlock _scopeLabel;
        private Border _scopeTrack;
        private Border _scopeUserBtn;
        private TextBlock _scopeUserText;
        private Border _scopeAllBtn;
        private System.Windows.Shapes.Path _scopeAllShield;
        private TextBlock _scopeAllText;
        private ModernCheckbox _chkDesktop;
        private ModernCheckbox _chkStartMenu;
        private ModernCheckbox _chkAutoStart;

        // Progress view elements
        private TextBlock _progTitle;
        private TextBlock _progPercentText;
        private Border[] _stepDots;
        private TextBlock[] _stepLabels;
        private Border _progTrack;
        private Border _progFill;
        private TranslateTransform _shimmerTranslate;
        private TextBlock _progStageText;
        private TextBlock _progTargetText;
        private Grid _featureCardsGrid;
        private Border[] _featureCards;
        private TextBlock[] _featureCardTitles;
        private TextBlock[] _featureCardDescs;

        // Complete view elements
        private TextBlock _doneTitle;
        private TextBlock _doneSubtitle;
        private Border _donePathPill;
        private TextBlock _donePathText;
        private Border _launchBtn;
        private TextBlock _launchBtnText;
        private Border _finishCloseBtn;
        private TextBlock _finishCloseBtnText;

        // Worker & progress telemetry
        private Process _workerProc;
        private DispatcherTimer _progressTimer;
        private string _ipcFilePath = "";
        private string _activeTargetDir = "";
        private string _currentPhase = "prepare";
        private double _displayedPct = 0.0;
        private double _targetPct = 4.0;
        private DateTime _installStartedUtc;
        private int _exitCode = 0;

        public int ResultExitCode
        {
            get { return _exitCode; }
        }

        public SetupWindow(SetupArgs args)
        {
            _args = args;
            _uiFont = new FontFamily("Segoe UI Variable Text, Segoe UI, PingFang SC, Microsoft YaHei UI, Microsoft YaHei");
            _isZh = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName.Equals("zh", StringComparison.OrdinalIgnoreCase);
            _isDark = DetectSystemDarkTheme();
            _isAdmin = DetectIsAdministrator();

            DetectExistingInstallations();

            Title = _args.ProductName;
            Width = 584;
            SizeToContent = SizeToContent.Height;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            ResizeMode = ResizeMode.NoResize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            UseLayoutRounding = true;
            SnapsToDevicePixels = true;
            FontFamily = _uiFont;
            TextOptions.SetTextFormattingMode(this, TextFormattingMode.Ideal);
            TextOptions.SetTextRenderingMode(this, TextRenderingMode.ClearType);

            BuildVisualTree();
            InitializeDefaultScopeAndPath();
            ApplyTheme(ThemePalette.Create(_isDark));
            ApplyLocalization();
            UpdateDiskSpaceInfo();

            SystemEvents.UserPreferenceChanged += OnSystemPreferenceChanged;
            Closed += delegate
            {
                SystemEvents.UserPreferenceChanged -= OnSystemPreferenceChanged;
                CleanupIpcFile();
            };
        }

        private void OnSystemPreferenceChanged(object sender, UserPreferenceChangedEventArgs e)
        {
            if (e.Category == UserPreferenceCategory.General)
            {
                Dispatcher.BeginInvoke(new Action(delegate
                {
                    bool sysDark = DetectSystemDarkTheme();
                    if (sysDark != _isDark)
                    {
                        _isDark = sysDark;
                        ApplyTheme(ThemePalette.Create(_isDark));
                    }
                }));
            }
        }

        private static bool DetectSystemDarkTheme()
        {
            try
            {
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"))
                {
                    if (key != null)
                    {
                        object val = key.GetValue("AppsUseLightTheme");
                        if (val is int)
                        {
                            return ((int)val) == 0;
                        }
                    }
                }
            }
            catch { }
            return false;
        }

        private static bool DetectIsAdministrator()
        {
            try
            {
                WindowsIdentity id = WindowsIdentity.GetCurrent();
                if (id != null)
                {
                    WindowsPrincipal principal = new WindowsPrincipal(id);
                    return principal.IsInRole(WindowsBuiltInRole.Administrator);
                }
            }
            catch { }
            return false;
        }

        private void DetectExistingInstallations()
        {
            if (!string.IsNullOrEmpty(_args.AppGuid))
            {
                string regSub = @"Software\" + _args.AppGuid;
                try
                {
                    using (RegistryKey k = Registry.CurrentUser.OpenSubKey(regSub))
                    {
                        if (k != null)
                        {
                            string loc = k.GetValue("InstallLocation") as string;
                            if (!string.IsNullOrEmpty(loc) && Directory.Exists(loc))
                            {
                                _hasExistingPerUser = true;
                                _existingPerUserDir = loc;
                            }
                        }
                    }
                }
                catch { }

                try
                {
                    using (RegistryKey baseKey = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry64))
                    using (RegistryKey k = baseKey.OpenSubKey(regSub))
                    {
                        if (k != null)
                        {
                            string loc = k.GetValue("InstallLocation") as string;
                            if (!string.IsNullOrEmpty(loc) && Directory.Exists(loc))
                            {
                                _hasExistingPerMachine = true;
                                _existingPerMachineDir = loc;
                            }
                        }
                    }
                }
                catch { }
            }
        }

        private string DefaultPerUserDir()
        {
            if (_hasExistingPerUser && !string.IsNullOrEmpty(_existingPerUserDir))
            {
                return _existingPerUserDir;
            }
            string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string slug = !string.IsNullOrEmpty(_args.AppFilename) ? _args.AppFilename : _args.PackageSlug;
            return System.IO.Path.Combine(System.IO.Path.Combine(localAppData, "Programs"), slug);
        }

        private string DefaultPerMachineDir()
        {
            if (_hasExistingPerMachine && !string.IsNullOrEmpty(_existingPerMachineDir))
            {
                return _existingPerMachineDir;
            }
            string pf = Environment.GetEnvironmentVariable("ProgramW6432");
            if (string.IsNullOrEmpty(pf))
            {
                pf = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
            }
            string folder = !string.IsNullOrEmpty(_args.AppFilename) ? _args.AppFilename : _args.ProductName;
            return System.IO.Path.Combine(pf, folder);
        }

        private void InitializeDefaultScopeAndPath()
        {
            if (_args.Mode == SetupMode.Uninstall)
            {
                _isAllUsers = string.Equals(_args.Scope, "all", StringComparison.OrdinalIgnoreCase);
                _activeTargetDir = !string.IsNullOrEmpty(_args.InstDir)
                    ? _args.InstDir
                    : (_isAllUsers ? DefaultPerMachineDir() : DefaultPerUserDir());
                _uninstPathValue.Text = _activeTargetDir;
                return;
            }

            if (!_hasExistingPerUser && _hasExistingPerMachine)
            {
                _isAllUsers = true;
            }
            else
            {
                _isAllUsers = false;
            }
            _userEditedPath = false;
            _pathTextBox.Text = _isAllUsers ? DefaultPerMachineDir() : DefaultPerUserDir();
            _userEditedPath = false;
        }

        private ImageSource LoadEmbeddedBrandIcon()
        {
            try
            {
                Assembly asm = Assembly.GetExecutingAssembly();
                using (Stream s = asm.GetManifestResourceStream("zeron.brand.png"))
                {
                    if (s != null)
                    {
                        BitmapImage bmp = new BitmapImage();
                        bmp.BeginInit();
                        bmp.CacheOption = BitmapCacheOption.OnLoad;
                        bmp.StreamSource = s;
                        bmp.EndInit();
                        bmp.Freeze();
                        return bmp;
                    }
                }
            }
            catch { }
            return null;
        }

        private void BuildVisualTree()
        {
            Grid outerWrap = new Grid();
            outerWrap.Margin = new Thickness(22);

            _cardShadow = new DropShadowEffect();
            _cardShadow.BlurRadius = 30;
            _cardShadow.ShadowDepth = 10;
            _cardShadow.Direction = 270;
            _cardShadow.Color = Colors.Black;
            _cardShadow.Opacity = 0.24;

            _cardBorder = new Border();
            _cardBorder.CornerRadius = new CornerRadius(16);
            _cardBorder.BorderThickness = new Thickness(1);
            _cardBorder.Effect = _cardShadow;
            _cardBorder.MouseLeftButtonDown += delegate(object sender, MouseButtonEventArgs e)
            {
                if (e.ButtonState == MouseButtonState.Pressed)
                {
                    try { DragMove(); } catch { }
                }
            };

            Grid cardRoot = new Grid();

            // Atmospheric background canvas clipped cleanly inside rounded rect
            Canvas decorCanvas = new Canvas();
            decorCanvas.IsHitTestVisible = false;
            decorCanvas.ClipToBounds = true;

            _glowSapphire = new Ellipse();
            _glowSapphire.Width = 320;
            _glowSapphire.Height = 200;
            Canvas.SetLeft(_glowSapphire, -70);
            Canvas.SetTop(_glowSapphire, -85);
            _glowSapphire.Fill = new RadialGradientBrush(
                Color.FromArgb(0x42, 0x16, 0x77, 0xFF),
                Color.FromArgb(0x00, 0x16, 0x77, 0xFF));

            _glowGold = new Ellipse();
            _glowGold.Width = 250;
            _glowGold.Height = 170;
            Canvas.SetLeft(_glowGold, 340);
            Canvas.SetTop(_glowGold, -75);
            _glowGold.Fill = new RadialGradientBrush(
                Color.FromArgb(0x2A, 0xF5, 0x9E, 0x0B),
                Color.FromArgb(0x00, 0xF5, 0x9E, 0x0B));

            decorCanvas.Children.Add(_glowSapphire);
            decorCanvas.Children.Add(_glowGold);

            _topHairline = new Border();
            _topHairline.Height = 1;
            _topHairline.VerticalAlignment = VerticalAlignment.Top;
            _topHairline.Margin = new Thickness(16, 0, 16, 0);
            _topHairline.IsHitTestVisible = false;

            StackPanel mainStack = new StackPanel();
            mainStack.Children.Add(BuildTitleBar());

            Grid bodyHost = new Grid();
            bodyHost.Margin = new Thickness(28, 6, 28, 24);

            _readyPanel = BuildReadyPanel();
            _progressPanel = BuildProgressPanel();
            _completePanel = BuildCompletePanel();

            _progressPanel.Visibility = Visibility.Collapsed;
            _completePanel.Visibility = Visibility.Collapsed;

            bodyHost.Children.Add(_readyPanel);
            bodyHost.Children.Add(_progressPanel);
            bodyHost.Children.Add(_completePanel);

            mainStack.Children.Add(bodyHost);

            cardRoot.Children.Add(decorCanvas);
            cardRoot.Children.Add(_topHairline);
            cardRoot.Children.Add(mainStack);
            cardRoot.SizeChanged += delegate(object s, SizeChangedEventArgs e)
            {
                RectangleGeometry clip = new RectangleGeometry(
                    new Rect(0, 0, Math.Max(0, e.NewSize.Width - 2), Math.Max(0, e.NewSize.Height - 2)),
                    15,
                    15);
                decorCanvas.Clip = clip;
            };

            _cardBorder.Child = cardRoot;
            outerWrap.Children.Add(_cardBorder);
            Content = outerWrap;
        }

        private UIElement BuildTitleBar()
        {
            Grid bar = new Grid();
            bar.Height = 42;
            bar.Margin = new Thickness(16, 4, 12, 0);
            bar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            bar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            StackPanel left = new StackPanel();
            left.Orientation = Orientation.Horizontal;
            left.VerticalAlignment = VerticalAlignment.Center;

            System.Windows.Shapes.Path spark = new System.Windows.Shapes.Path();
            spark.Data = Geometry.Parse("M 7,0 Q 7.9,5.1 13,6 Q 7.9,6.9 7,12 Q 6.1,6.9 1,6 Q 6.1,5.1 7,0 Z");
            spark.Fill = new LinearGradientBrush(
                Color.FromRgb(0xFD, 0xE0, 0x47),
                Color.FromRgb(0xF5, 0x9E, 0x0B),
                45);
            spark.VerticalAlignment = VerticalAlignment.Center;
            spark.Margin = new Thickness(2, 0, 7, 0);

            _topBrandText = new TextBlock();
            _topBrandText.FontSize = 11.5;
            _topBrandText.FontWeight = FontWeights.SemiBold;
            _topBrandText.VerticalAlignment = VerticalAlignment.Center;

            _topModePill = new Border();
            _topModePill.CornerRadius = new CornerRadius(5);
            _topModePill.Padding = new Thickness(6, 1.5, 6, 1.5);
            _topModePill.Margin = new Thickness(8, 0, 0, 0);
            _topModePill.VerticalAlignment = VerticalAlignment.Center;

            _topModeText = new TextBlock();
            _topModeText.FontSize = 10.5;
            _topModeText.FontWeight = FontWeights.Medium;
            _topModePill.Child = _topModeText;

            left.Children.Add(spark);
            left.Children.Add(_topBrandText);
            left.Children.Add(_topModePill);
            Grid.SetColumn(left, 0);

            StackPanel right = new StackPanel();
            right.Orientation = Orientation.Horizontal;
            right.VerticalAlignment = VerticalAlignment.Center;

            // Language toggle pill
            _langBtn = CreateCaptionButton(36, 26);
            _langBtnText = new TextBlock();
            _langBtnText.FontSize = 11;
            _langBtnText.FontWeight = FontWeights.SemiBold;
            _langBtnText.HorizontalAlignment = HorizontalAlignment.Center;
            _langBtnText.VerticalAlignment = VerticalAlignment.Center;
            _langBtn.Child = _langBtnText;
            _langBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                _isZh = !_isZh;
                ApplyLocalization();
                UpdateDiskSpaceInfo();
                e.Handled = true;
            };

            // Theme toggle button
            _themeBtn = CreateCaptionButton(28, 26);
            _themeBtn.Margin = new Thickness(4, 0, 0, 0);
            _themeIcon = new System.Windows.Shapes.Path();
            _themeIcon.StrokeThickness = 1.4;
            _themeIcon.Width = 14;
            _themeIcon.Height = 14;
            _themeIcon.Stretch = Stretch.Uniform;
            _themeIcon.HorizontalAlignment = HorizontalAlignment.Center;
            _themeIcon.VerticalAlignment = VerticalAlignment.Center;
            _themeBtn.Child = _themeIcon;
            _themeBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                _isDark = !_isDark;
                ApplyTheme(ThemePalette.Create(_isDark));
                e.Handled = true;
            };

            // Minimize button
            _minBtn = CreateCaptionButton(28, 26);
            _minBtn.Margin = new Thickness(4, 0, 0, 0);
            _minIcon = new System.Windows.Shapes.Path();
            _minIcon.Data = Geometry.Parse("M 0,5 L 10,5");
            _minIcon.StrokeThickness = 1.4;
            _minIcon.HorizontalAlignment = HorizontalAlignment.Center;
            _minIcon.VerticalAlignment = VerticalAlignment.Center;
            _minBtn.Child = _minIcon;
            _minBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                WindowState = WindowState.Minimized;
                e.Handled = true;
            };

            // Close button
            _closeBtn = CreateCaptionButton(28, 26, true);
            _closeBtn.Margin = new Thickness(2, 0, 0, 0);
            _closeIcon = new System.Windows.Shapes.Path();
            _closeIcon.Data = Geometry.Parse("M 0,0 L 9,9 M 9,0 L 0,9");
            _closeIcon.StrokeThickness = 1.4;
            _closeIcon.HorizontalAlignment = HorizontalAlignment.Center;
            _closeIcon.VerticalAlignment = VerticalAlignment.Center;
            _closeBtn.Child = _closeIcon;
            _closeBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                if (_workerRunning)
                {
                    return;
                }
                _exitCode = (_stage == ViewStage.Complete) ? 0 : 1223;
                Close();
            };

            right.Children.Add(_langBtn);
            right.Children.Add(_themeBtn);
            right.Children.Add(_minBtn);
            right.Children.Add(_closeBtn);
            Grid.SetColumn(right, 1);

            bar.Children.Add(left);
            bar.Children.Add(right);
            return bar;
        }

        private Border CreateCaptionButton(double width, double height, bool isDangerClose = false)
        {
            Border b = new Border();
            b.Width = width;
            b.Height = height;
            b.CornerRadius = new CornerRadius(6);
            b.Background = Brushes.Transparent;
            b.Cursor = Cursors.Hand;
            b.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };
            b.MouseEnter += delegate
            {
                if (_palette == null) return;
                if (isDangerClose)
                {
                    if (_workerRunning) return;
                    b.Background = new SolidColorBrush(Color.FromArgb(0xE8, 0xEF, 0x44, 0x44));
                    _closeIcon.Stroke = Brushes.White;
                }
                else
                {
                    b.Background = new SolidColorBrush(_palette.GhostHoverBg);
                }
            };
            b.MouseLeave += delegate
            {
                b.Background = Brushes.Transparent;
                if (isDangerClose && _palette != null)
                {
                    _closeIcon.Stroke = new SolidColorBrush(_palette.TextSecondary);
                }
            };
            return b;
        }

        private UIElement CreateBrandIconElement(double size, bool showSuccessBadge, bool showUninstallBadge)
        {
            Grid host = new Grid();
            host.Width = size + 8;
            host.Height = size + 8;
            host.HorizontalAlignment = HorizontalAlignment.Center;

            Border iconCard = new Border();
            iconCard.Width = size;
            iconCard.Height = size;
            iconCard.CornerRadius = new CornerRadius(size * 0.23);
            iconCard.Effect = new DropShadowEffect
            {
                Color = Color.FromRgb(0x16, 0x77, 0xFF),
                BlurRadius = 20,
                ShadowDepth = 4,
                Opacity = 0.28
            };

            ImageSource imgSrc = LoadEmbeddedBrandIcon();
            if (imgSrc != null)
            {
                Image img = new Image();
                img.Source = imgSrc;
                img.Width = size;
                img.Height = size;
                img.Stretch = Stretch.Uniform;
                RenderOptions.SetBitmapScalingMode(img, BitmapScalingMode.HighQuality);
                iconCard.Child = img;
            }
            else
            {
                iconCard.Background = new LinearGradientBrush(
                    Color.FromRgb(0x38, 0x95, 0xFF),
                    Color.FromRgb(0x09, 0x58, 0xD9),
                    45);
                TextBlock fallbackGlyph = new TextBlock();
                fallbackGlyph.Text = "\u85AA";
                fallbackGlyph.Foreground = Brushes.White;
                fallbackGlyph.FontSize = size * 0.48;
                fallbackGlyph.FontWeight = FontWeights.Bold;
                fallbackGlyph.HorizontalAlignment = HorizontalAlignment.Center;
                fallbackGlyph.VerticalAlignment = VerticalAlignment.Center;
                iconCard.Child = fallbackGlyph;
            }
            host.Children.Add(iconCard);

            if (showSuccessBadge || showUninstallBadge)
            {
                Border badge = new Border();
                badge.Width = 24;
                badge.Height = 24;
                badge.CornerRadius = new CornerRadius(12);
                badge.BorderThickness = new Thickness(2.2);
                badge.BorderBrush = Brushes.White;
                badge.Background = new SolidColorBrush(
                    showSuccessBadge
                        ? Color.FromRgb(0x16, 0xA3, 0x4A)
                        : Color.FromRgb(0xEF, 0x44, 0x44));
                badge.HorizontalAlignment = HorizontalAlignment.Right;
                badge.VerticalAlignment = VerticalAlignment.Bottom;

                Viewbox vbBadge = new Viewbox();
                vbBadge.Width = showSuccessBadge ? 11 : 9;
                vbBadge.Height = showSuccessBadge ? 11 : 9;
                vbBadge.HorizontalAlignment = HorizontalAlignment.Center;
                vbBadge.VerticalAlignment = VerticalAlignment.Center;

                System.Windows.Shapes.Path glyph = new System.Windows.Shapes.Path();
                glyph.Data = Geometry.Parse(
                    showSuccessBadge
                        ? "M 1,5.5 L 4.3,8.8 L 10.5,2.2"
                        : "M 1,1 L 8,8 M 8,1 L 1,8");
                glyph.Stroke = Brushes.White;
                glyph.StrokeThickness = 2.0;
                glyph.StrokeStartLineCap = PenLineCap.Round;
                glyph.StrokeEndLineCap = PenLineCap.Round;
                glyph.StrokeLineJoin = PenLineJoin.Round;
                vbBadge.Child = glyph;
                badge.Child = vbBadge;
                host.Children.Add(badge);
            }

            return host;
        }

        private StackPanel BuildReadyPanel()
        {
            StackPanel panel = new StackPanel();

            _heroIconShell = new Border();
            _heroIconShell.Margin = new Thickness(0, 6, 0, 12);
            _heroIconShell.Child = CreateBrandIconElement(
                74,
                false,
                _args.Mode == SetupMode.Uninstall);
            panel.Children.Add(_heroIconShell);

            _heroTitle = new TextBlock();
            _heroTitle.FontSize = 22.5;
            _heroTitle.FontWeight = FontWeights.Bold;
            _heroTitle.HorizontalAlignment = HorizontalAlignment.Center;
            panel.Children.Add(_heroTitle);

            StackPanel subRow = new StackPanel();
            subRow.Orientation = Orientation.Horizontal;
            subRow.HorizontalAlignment = HorizontalAlignment.Center;
            subRow.Margin = new Thickness(0, 6, 0, 0);

            _heroSubtitle = new TextBlock();
            _heroSubtitle.FontSize = 13;
            _heroSubtitle.VerticalAlignment = VerticalAlignment.Center;

            _versionPill = new Border();
            _versionPill.CornerRadius = new CornerRadius(6);
            _versionPill.BorderThickness = new Thickness(1);
            _versionPill.Padding = new Thickness(7, 1.5, 7, 1.5);
            _versionPill.Margin = new Thickness(8, 0, 0, 0);
            _versionPill.VerticalAlignment = VerticalAlignment.Center;

            _versionPillText = new TextBlock();
            _versionPillText.FontSize = 11;
            _versionPillText.FontWeight = FontWeights.SemiBold;
            _versionPill.Child = _versionPillText;

            subRow.Children.Add(_heroSubtitle);
            subRow.Children.Add(_versionPill);
            panel.Children.Add(subRow);

            // Upgrade auto-detection pill
            _upgradeBanner = new Border();
            _upgradeBanner.CornerRadius = new CornerRadius(8);
            _upgradeBanner.BorderThickness = new Thickness(1);
            _upgradeBanner.Padding = new Thickness(11, 5, 11, 5);
            _upgradeBanner.Margin = new Thickness(0, 11, 0, 0);
            _upgradeBanner.HorizontalAlignment = HorizontalAlignment.Center;
            _upgradeBanner.Visibility = Visibility.Collapsed;

            _upgradeBannerText = new TextBlock();
            _upgradeBannerText.FontSize = 11.5;
            _upgradeBannerText.FontWeight = FontWeights.Medium;
            _upgradeBanner.Child = _upgradeBannerText;
            panel.Children.Add(_upgradeBanner);

            // Inline warning / running-app banner
            _warningBanner = new Border();
            _warningBanner.CornerRadius = new CornerRadius(10);
            _warningBanner.BorderThickness = new Thickness(1);
            _warningBanner.Padding = new Thickness(12, 9, 12, 9);
            _warningBanner.Margin = new Thickness(0, 12, 0, 0);
            _warningBanner.Visibility = Visibility.Collapsed;

            Grid warnGrid = new Grid();
            warnGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            warnGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _warningText = new TextBlock();
            _warningText.FontSize = 12;
            _warningText.TextWrapping = TextWrapping.Wrap;
            _warningText.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(_warningText, 0);

            _closeRunningAppBtn = new Border();
            _closeRunningAppBtn.CornerRadius = new CornerRadius(7);
            _closeRunningAppBtn.Padding = new Thickness(10, 5, 10, 5);
            _closeRunningAppBtn.Margin = new Thickness(10, 0, 0, 0);
            _closeRunningAppBtn.Cursor = Cursors.Hand;
            _closeRunningAppBtn.VerticalAlignment = VerticalAlignment.Center;
            _closeRunningAppBtn.Visibility = Visibility.Collapsed;
            _closeRunningAppBtn.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };
            _closeRunningAppBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                CloseRunningAppAndProceed();
            };

            _closeRunningAppBtnText = new TextBlock();
            _closeRunningAppBtnText.FontSize = 11.5;
            _closeRunningAppBtnText.FontWeight = FontWeights.SemiBold;
            _closeRunningAppBtn.Child = _closeRunningAppBtnText;
            Grid.SetColumn(_closeRunningAppBtn, 1);

            warnGrid.Children.Add(_warningText);
            warnGrid.Children.Add(_closeRunningAppBtn);
            _warningBanner.Child = warnGrid;
            panel.Children.Add(_warningBanner);

            // Uninstall info card (shown only in Uninstall mode)
            _uninstInfoCard = new Border();
            _uninstInfoCard.CornerRadius = new CornerRadius(12);
            _uninstInfoCard.BorderThickness = new Thickness(1);
            _uninstInfoCard.Padding = new Thickness(16, 13, 16, 13);
            _uninstInfoCard.Margin = new Thickness(0, 18, 0, 4);
            _uninstInfoCard.Visibility = (_args.Mode == SetupMode.Uninstall) ? Visibility.Visible : Visibility.Collapsed;

            StackPanel uninstStack = new StackPanel();
            _uninstPathLabel = new TextBlock();
            _uninstPathLabel.FontSize = 11.5;
            _uninstPathLabel.FontWeight = FontWeights.SemiBold;

            _uninstPathValue = new TextBlock();
            _uninstPathValue.FontSize = 12;
            _uninstPathValue.Margin = new Thickness(0, 3, 0, 11);
            _uninstPathValue.TextTrimming = TextTrimming.CharacterEllipsis;

            _deleteAppDataCheck = new ModernCheckbox(false);
            _deleteAppDataHint = new TextBlock();
            _deleteAppDataHint.FontSize = 11;
            _deleteAppDataHint.Margin = new Thickness(28, 2, 0, 0);
            _deleteAppDataHint.TextWrapping = TextWrapping.Wrap;

            uninstStack.Children.Add(_uninstPathLabel);
            uninstStack.Children.Add(_uninstPathValue);
            uninstStack.Children.Add(_deleteAppDataCheck);
            uninstStack.Children.Add(_deleteAppDataHint);
            _uninstInfoCard.Child = uninstStack;
            panel.Children.Add(_uninstInfoCard);

            // Action CTA row
            StackPanel ctaRow = new StackPanel();
            ctaRow.Orientation = Orientation.Horizontal;
            ctaRow.HorizontalAlignment = HorizontalAlignment.Center;
            ctaRow.Margin = new Thickness(0, 22, 0, 0);

            _cancelUninstBtn = new Border();
            _cancelUninstBtn.Width = 124;
            _cancelUninstBtn.Height = 44;
            _cancelUninstBtn.CornerRadius = new CornerRadius(11);
            _cancelUninstBtn.BorderThickness = new Thickness(1);
            _cancelUninstBtn.Margin = new Thickness(0, 0, 12, 0);
            _cancelUninstBtn.Cursor = Cursors.Hand;
            _cancelUninstBtn.Visibility = (_args.Mode == SetupMode.Uninstall) ? Visibility.Visible : Visibility.Collapsed;
            _cancelUninstBtn.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };
            _cancelUninstBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                _exitCode = 1223;
                Close();
            };

            _cancelUninstBtnText = new TextBlock();
            _cancelUninstBtnText.FontSize = 14;
            _cancelUninstBtnText.FontWeight = FontWeights.SemiBold;
            _cancelUninstBtnText.HorizontalAlignment = HorizontalAlignment.Center;
            _cancelUninstBtnText.VerticalAlignment = VerticalAlignment.Center;
            _cancelUninstBtn.Child = _cancelUninstBtnText;

            _primaryBtn = new Border();
            _primaryBtn.Width = (_args.Mode == SetupMode.Uninstall) ? 184 : 268;
            _primaryBtn.Height = 46;
            _primaryBtn.CornerRadius = new CornerRadius(12);
            _primaryBtn.Cursor = Cursors.Hand;
            _primaryBtn.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };
            _primaryBtn.MouseEnter += delegate { RefreshPrimaryButtonBrush(true); };
            _primaryBtn.MouseLeave += delegate { RefreshPrimaryButtonBrush(false); };
            _primaryBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                OnPrimaryActionClicked();
            };

            StackPanel primaryInner = new StackPanel();
            primaryInner.Orientation = Orientation.Horizontal;
            primaryInner.HorizontalAlignment = HorizontalAlignment.Center;
            primaryInner.VerticalAlignment = VerticalAlignment.Center;

            _primaryBtnShield = CreateShieldPath(Brushes.White, 14);
            _primaryBtnShield.Margin = new Thickness(0, 0, 7, 0);
            _primaryBtnShield.Visibility = Visibility.Collapsed;

            _primaryBtnText = new TextBlock();
            _primaryBtnText.Foreground = Brushes.White;
            _primaryBtnText.FontSize = 15.5;
            _primaryBtnText.FontWeight = FontWeights.SemiBold;
            _primaryBtnText.VerticalAlignment = VerticalAlignment.Center;

            primaryInner.Children.Add(_primaryBtnShield);
            primaryInner.Children.Add(_primaryBtnText);
            _primaryBtn.Child = primaryInner;

            ctaRow.Children.Add(_cancelUninstBtn);
            ctaRow.Children.Add(_primaryBtn);
            panel.Children.Add(ctaRow);

            // Install-only custom drawer toggle + drawer
            if (_args.Mode == SetupMode.Install)
            {
                StackPanel toggleWrap = new StackPanel();
                toggleWrap.HorizontalAlignment = HorizontalAlignment.Center;
                toggleWrap.Margin = new Thickness(0, 14, 0, 0);

                _drawerToggleBtn = new Border();
                _drawerToggleBtn.CornerRadius = new CornerRadius(8);
                _drawerToggleBtn.Padding = new Thickness(12, 5, 12, 5);
                _drawerToggleBtn.HorizontalAlignment = HorizontalAlignment.Center;
                _drawerToggleBtn.Cursor = Cursors.Hand;
                _drawerToggleBtn.Background = Brushes.Transparent;
                _drawerToggleBtn.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };
                _drawerToggleBtn.MouseEnter += delegate
                {
                    if (_palette != null) _drawerToggleBtn.Background = new SolidColorBrush(_palette.GhostHoverBg);
                };
                _drawerToggleBtn.MouseLeave += delegate
                {
                    _drawerToggleBtn.Background = Brushes.Transparent;
                };
                _drawerToggleBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
                {
                    e.Handled = true;
                    ToggleCustomDrawer();
                };

                StackPanel toggleRow = new StackPanel();
                toggleRow.Orientation = Orientation.Horizontal;
                toggleRow.VerticalAlignment = VerticalAlignment.Center;

                _drawerToggleText = new TextBlock();
                _drawerToggleText.FontSize = 12.5;
                _drawerToggleText.FontWeight = FontWeights.Medium;
                _drawerToggleText.VerticalAlignment = VerticalAlignment.Center;

                _drawerChevron = new System.Windows.Shapes.Path();
                _drawerChevron.Data = Geometry.Parse("M 0,0 L 4.5,4.5 L 9,0");
                _drawerChevron.StrokeThickness = 1.6;
                _drawerChevron.StrokeStartLineCap = PenLineCap.Round;
                _drawerChevron.StrokeEndLineCap = PenLineCap.Round;
                _drawerChevron.StrokeLineJoin = PenLineJoin.Round;
                _drawerChevron.Margin = new Thickness(6, 1, 0, 0);
                _drawerChevron.VerticalAlignment = VerticalAlignment.Center;
                _drawerChevron.RenderTransformOrigin = new Point(0.5, 0.5);
                _drawerChevron.RenderTransform = new RotateTransform(0);

                toggleRow.Children.Add(_drawerToggleText);
                toggleRow.Children.Add(_drawerChevron);
                _drawerToggleBtn.Child = toggleRow;

                _drawerSummaryHint = new TextBlock();
                _drawerSummaryHint.FontSize = 11.5;
                _drawerSummaryHint.HorizontalAlignment = HorizontalAlignment.Center;
                _drawerSummaryHint.Margin = new Thickness(0, 3, 0, 0);

                toggleWrap.Children.Add(_drawerToggleBtn);
                toggleWrap.Children.Add(_drawerSummaryHint);
                panel.Children.Add(toggleWrap);

                _optionsDrawer = BuildOptionsDrawer();
                _optionsDrawer.Visibility = Visibility.Collapsed;
                panel.Children.Add(_optionsDrawer);
            }

            return panel;
        }

        private Border BuildOptionsDrawer()
        {
            Border drawer = new Border();
            drawer.CornerRadius = new CornerRadius(12);
            drawer.BorderThickness = new Thickness(1);
            drawer.Padding = new Thickness(16, 14, 16, 14);
            drawer.Margin = new Thickness(0, 12, 0, 0);
            drawer.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };

            StackPanel stack = new StackPanel();

            // Row 1: Install directory header + live disk space
            Grid locHeader = new Grid();
            locHeader.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            locHeader.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            _locLabel = new TextBlock();
            _locLabel.FontSize = 12;
            _locLabel.FontWeight = FontWeights.SemiBold;
            Grid.SetColumn(_locLabel, 0);

            _diskSpaceText = new TextBlock();
            _diskSpaceText.FontSize = 11.5;
            _diskSpaceText.HorizontalAlignment = HorizontalAlignment.Right;
            _diskSpaceText.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(_diskSpaceText, 1);

            locHeader.Children.Add(_locLabel);
            locHeader.Children.Add(_diskSpaceText);
            stack.Children.Add(locHeader);

            // Path input bar
            _pathInputShell = new Border();
            _pathInputShell.CornerRadius = new CornerRadius(9);
            _pathInputShell.BorderThickness = new Thickness(1);
            _pathInputShell.Padding = new Thickness(10, 4, 4, 4);
            _pathInputShell.Margin = new Thickness(0, 6, 0, 12);

            Grid pathGrid = new Grid();
            pathGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            pathGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _pathTextBox = new TextBox();
            _pathTextBox.BorderThickness = new Thickness(0);
            _pathTextBox.Background = Brushes.Transparent;
            _pathTextBox.FontSize = 12.2;
            _pathTextBox.VerticalContentAlignment = VerticalAlignment.Center;
            _pathTextBox.Padding = new Thickness(0, 3, 6, 3);
            _pathTextBox.GotFocus += delegate
            {
                if (_palette != null) _pathInputShell.BorderBrush = new SolidColorBrush(_palette.Accent);
            };
            _pathTextBox.LostFocus += delegate
            {
                if (_palette != null) _pathInputShell.BorderBrush = new SolidColorBrush(_palette.InputBorder);
            };
            _pathTextBox.TextChanged += delegate
            {
                _userEditedPath = true;
                HideWarning();
                UpdateDiskSpaceInfo();
                UpdateSummaryHint();
            };
            Grid.SetColumn(_pathTextBox, 0);

            _browseBtn = new Border();
            _browseBtn.CornerRadius = new CornerRadius(6);
            _browseBtn.BorderThickness = new Thickness(1);
            _browseBtn.Padding = new Thickness(11, 5, 11, 5);
            _browseBtn.Cursor = Cursors.Hand;
            _browseBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                BrowseInstallFolder();
            };

            _browseBtnText = new TextBlock();
            _browseBtnText.FontSize = 11.8;
            _browseBtnText.FontWeight = FontWeights.Medium;
            _browseBtn.Child = _browseBtnText;
            Grid.SetColumn(_browseBtn, 1);

            pathGrid.Children.Add(_pathTextBox);
            pathGrid.Children.Add(_browseBtn);
            _pathInputShell.Child = pathGrid;
            stack.Children.Add(_pathInputShell);

            // Row 2: Install Scope segmented control
            _scopeLabel = new TextBlock();
            _scopeLabel.FontSize = 12;
            _scopeLabel.FontWeight = FontWeights.SemiBold;
            _scopeLabel.Margin = new Thickness(0, 0, 0, 6);
            stack.Children.Add(_scopeLabel);

            _scopeTrack = new Border();
            _scopeTrack.CornerRadius = new CornerRadius(9);
            _scopeTrack.Padding = new Thickness(3);
            _scopeTrack.Margin = new Thickness(0, 0, 0, 12);

            Grid scopeGrid = new Grid();
            scopeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            scopeGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            _scopeUserBtn = new Border();
            _scopeUserBtn.CornerRadius = new CornerRadius(7);
            _scopeUserBtn.BorderThickness = new Thickness(1);
            _scopeUserBtn.Padding = new Thickness(8, 6, 8, 6);
            _scopeUserBtn.Cursor = Cursors.Hand;
            _scopeUserBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                SetInstallScope(false);
            };
            _scopeUserText = new TextBlock();
            _scopeUserText.FontSize = 11.8;
            _scopeUserText.FontWeight = FontWeights.Medium;
            _scopeUserText.HorizontalAlignment = HorizontalAlignment.Center;
            _scopeUserBtn.Child = _scopeUserText;
            Grid.SetColumn(_scopeUserBtn, 0);

            _scopeAllBtn = new Border();
            _scopeAllBtn.CornerRadius = new CornerRadius(7);
            _scopeAllBtn.BorderThickness = new Thickness(1);
            _scopeAllBtn.Padding = new Thickness(8, 6, 8, 6);
            _scopeAllBtn.Cursor = Cursors.Hand;
            _scopeAllBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                SetInstallScope(true);
            };

            StackPanel scopeAllRow = new StackPanel();
            scopeAllRow.Orientation = Orientation.Horizontal;
            scopeAllRow.HorizontalAlignment = HorizontalAlignment.Center;
            scopeAllRow.VerticalAlignment = VerticalAlignment.Center;

            _scopeAllShield = CreateShieldPath(Brushes.Gray, 12);
            _scopeAllShield.Margin = new Thickness(0, 0, 5, 0);
            _scopeAllShield.Visibility = _isAdmin ? Visibility.Collapsed : Visibility.Visible;

            _scopeAllText = new TextBlock();
            _scopeAllText.FontSize = 11.8;
            _scopeAllText.FontWeight = FontWeights.Medium;

            scopeAllRow.Children.Add(_scopeAllShield);
            scopeAllRow.Children.Add(_scopeAllText);
            _scopeAllBtn.Child = scopeAllRow;
            Grid.SetColumn(_scopeAllBtn, 1);

            scopeGrid.Children.Add(_scopeUserBtn);
            scopeGrid.Children.Add(_scopeAllBtn);
            _scopeTrack.Child = scopeGrid;
            stack.Children.Add(_scopeTrack);

            // Row 3: Checkboxes
            WrapPanel checksRow = new WrapPanel();
            checksRow.Orientation = Orientation.Horizontal;

            _chkDesktop = new ModernCheckbox(true);
            _chkDesktop.Margin = new Thickness(0, 0, 14, 0);
            _chkDesktop.CheckedChanged += delegate { UpdateSummaryHint(); };

            _chkStartMenu = new ModernCheckbox(true);
            _chkStartMenu.Margin = new Thickness(0, 0, 14, 0);

            _chkAutoStart = new ModernCheckbox(false);

            checksRow.Children.Add(_chkDesktop);
            checksRow.Children.Add(_chkStartMenu);
            checksRow.Children.Add(_chkAutoStart);
            stack.Children.Add(checksRow);

            drawer.Child = stack;
            return drawer;
        }

        private StackPanel BuildProgressPanel()
        {
            StackPanel panel = new StackPanel();

            // Compact top brand + title + big numeric percentage
            Grid header = new Grid();
            header.Margin = new Thickness(0, 8, 0, 18);
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            UIElement miniIcon = CreateBrandIconElement(46, false, _args.Mode == SetupMode.Uninstall);
            Grid.SetColumn(miniIcon, 0);

            StackPanel titleCol = new StackPanel();
            titleCol.Margin = new Thickness(13, 0, 10, 0);
            titleCol.VerticalAlignment = VerticalAlignment.Center;

            _progTitle = new TextBlock();
            _progTitle.FontSize = 17.5;
            _progTitle.FontWeight = FontWeights.Bold;

            _progStageText = new TextBlock();
            _progStageText.FontSize = 12.2;
            _progStageText.Margin = new Thickness(0, 3, 0, 0);
            _progStageText.TextTrimming = TextTrimming.CharacterEllipsis;

            titleCol.Children.Add(_progTitle);
            titleCol.Children.Add(_progStageText);
            Grid.SetColumn(titleCol, 1);

            _progPercentText = new TextBlock();
            _progPercentText.FontSize = 24;
            _progPercentText.FontWeight = FontWeights.Bold;
            _progPercentText.VerticalAlignment = VerticalAlignment.Center;
            _progPercentText.Text = "0%";
            Grid.SetColumn(_progPercentText, 2);

            header.Children.Add(miniIcon);
            header.Children.Add(titleCol);
            header.Children.Add(_progPercentText);
            panel.Children.Add(header);

            // 3-step milestone bar
            Grid stepper = new Grid();
            stepper.Margin = new Thickness(0, 0, 0, 14);
            stepper.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            stepper.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            stepper.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            _stepDots = new Border[3];
            _stepLabels = new TextBlock[3];
            for (int i = 0; i < 3; i++)
            {
                StackPanel sp = new StackPanel();
                sp.Orientation = Orientation.Horizontal;
                sp.HorizontalAlignment = (i == 0)
                    ? HorizontalAlignment.Left
                    : ((i == 1) ? HorizontalAlignment.Center : HorizontalAlignment.Right);

                Border dot = new Border();
                dot.Width = 18;
                dot.Height = 18;
                dot.CornerRadius = new CornerRadius(9);
                dot.VerticalAlignment = VerticalAlignment.Center;

                TextBlock num = new TextBlock();
                num.Text = (i + 1).ToString();
                num.FontSize = 10.5;
                num.FontWeight = FontWeights.Bold;
                num.Foreground = Brushes.White;
                num.HorizontalAlignment = HorizontalAlignment.Center;
                num.VerticalAlignment = VerticalAlignment.Center;
                dot.Child = num;

                TextBlock lbl = new TextBlock();
                lbl.FontSize = 11.8;
                lbl.FontWeight = FontWeights.Medium;
                lbl.Margin = new Thickness(6, 0, 0, 0);
                lbl.VerticalAlignment = VerticalAlignment.Center;

                _stepDots[i] = dot;
                _stepLabels[i] = lbl;

                sp.Children.Add(dot);
                sp.Children.Add(lbl);
                Grid.SetColumn(sp, i);
                stepper.Children.Add(sp);
            }
            panel.Children.Add(stepper);

            // Progress bar track + gradient fill + moving shimmer
            _progTrack = new Border();
            _progTrack.Height = 9;
            _progTrack.CornerRadius = new CornerRadius(4.5);
            _progTrack.ClipToBounds = true;

            Grid trackInner = new Grid();
            _progFill = new Border();
            _progFill.Height = 9;
            _progFill.CornerRadius = new CornerRadius(4.5);
            _progFill.HorizontalAlignment = HorizontalAlignment.Left;
            _progFill.Width = 12;
            _progFill.ClipToBounds = true;
            _progFill.Background = new LinearGradientBrush(
                new GradientStopCollection
                {
                    new GradientStop(Color.FromRgb(0x16, 0x77, 0xFF), 0.0),
                    new GradientStop(Color.FromRgb(0x38, 0x95, 0xFF), 0.65),
                    new GradientStop(Color.FromRgb(0x69, 0xB1, 0xFF), 1.0)
                },
                new Point(0, 0.5),
                new Point(1, 0.5));

            Border shimmer = new Border();
            shimmer.Width = 90;
            shimmer.Height = 9;
            shimmer.HorizontalAlignment = HorizontalAlignment.Left;
            shimmer.Background = new LinearGradientBrush(
                new GradientStopCollection
                {
                    new GradientStop(Color.FromArgb(0x00, 0xFF, 0xFF, 0xFF), 0.0),
                    new GradientStop(Color.FromArgb(0x66, 0xFF, 0xFF, 0xFF), 0.5),
                    new GradientStop(Color.FromArgb(0x00, 0xFF, 0xFF, 0xFF), 1.0)
                },
                new Point(0, 0.5),
                new Point(1, 0.5));
            _shimmerTranslate = new TranslateTransform(-90, 0);
            shimmer.RenderTransform = _shimmerTranslate;
            _progFill.Child = shimmer;

            trackInner.Children.Add(_progFill);
            _progTrack.Child = trackInner;
            panel.Children.Add(_progTrack);

            _progTargetText = new TextBlock();
            _progTargetText.FontSize = 11.2;
            _progTargetText.Margin = new Thickness(0, 8, 0, 0);
            _progTargetText.TextTrimming = TextTrimming.CharacterEllipsis;
            panel.Children.Add(_progTargetText);

            // 3 enterprise value cards (shown during install)
            _featureCardsGrid = new Grid();
            _featureCardsGrid.Margin = new Thickness(0, 18, 0, 2);
            _featureCardsGrid.Visibility = (_args.Mode == SetupMode.Install) ? Visibility.Visible : Visibility.Collapsed;
            _featureCardsGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            _featureCardsGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(10) });
            _featureCardsGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            _featureCardsGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(10) });
            _featureCardsGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            _featureCards = new Border[3];
            _featureCardTitles = new TextBlock[3];
            _featureCardDescs = new TextBlock[3];
            for (int i = 0; i < 3; i++)
            {
                Border fc = new Border();
                fc.CornerRadius = new CornerRadius(10);
                fc.BorderThickness = new Thickness(1);
                fc.Padding = new Thickness(11, 10, 11, 10);

                StackPanel fcs = new StackPanel();
                TextBlock ft = new TextBlock();
                ft.FontSize = 12;
                ft.FontWeight = FontWeights.SemiBold;

                TextBlock fd = new TextBlock();
                fd.FontSize = 11;
                fd.Margin = new Thickness(0, 3, 0, 0);
                fd.TextWrapping = TextWrapping.Wrap;

                fcs.Children.Add(ft);
                fcs.Children.Add(fd);
                fc.Child = fcs;

                _featureCards[i] = fc;
                _featureCardTitles[i] = ft;
                _featureCardDescs[i] = fd;

                Grid.SetColumn(fc, i * 2);
                _featureCardsGrid.Children.Add(fc);
            }
            panel.Children.Add(_featureCardsGrid);

            return panel;
        }

        private StackPanel BuildCompletePanel()
        {
            StackPanel panel = new StackPanel();

            Border doneIconWrap = new Border();
            doneIconWrap.Margin = new Thickness(0, 8, 0, 14);
            doneIconWrap.Child = CreateBrandIconElement(72, true, false);
            panel.Children.Add(doneIconWrap);

            _doneTitle = new TextBlock();
            _doneTitle.FontSize = 21.5;
            _doneTitle.FontWeight = FontWeights.Bold;
            _doneTitle.HorizontalAlignment = HorizontalAlignment.Center;
            panel.Children.Add(_doneTitle);

            _doneSubtitle = new TextBlock();
            _doneSubtitle.FontSize = 13;
            _doneSubtitle.Margin = new Thickness(0, 6, 0, 0);
            _doneSubtitle.HorizontalAlignment = HorizontalAlignment.Center;
            _doneSubtitle.TextAlignment = TextAlignment.Center;
            _doneSubtitle.TextWrapping = TextWrapping.Wrap;
            panel.Children.Add(_doneSubtitle);

            _donePathPill = new Border();
            _donePathPill.CornerRadius = new CornerRadius(8);
            _donePathPill.BorderThickness = new Thickness(1);
            _donePathPill.Padding = new Thickness(12, 5, 12, 5);
            _donePathPill.Margin = new Thickness(0, 13, 0, 0);
            _donePathPill.HorizontalAlignment = HorizontalAlignment.Center;
            _donePathPill.Visibility = (_args.Mode == SetupMode.Install) ? Visibility.Visible : Visibility.Collapsed;

            _donePathText = new TextBlock();
            _donePathText.FontSize = 11.5;
            _donePathText.MaxWidth = 440;
            _donePathText.TextTrimming = TextTrimming.CharacterEllipsis;
            _donePathPill.Child = _donePathText;
            panel.Children.Add(_donePathPill);

            _launchBtn = new Border();
            _launchBtn.Width = 264;
            _launchBtn.Height = 46;
            _launchBtn.CornerRadius = new CornerRadius(12);
            _launchBtn.Margin = new Thickness(0, 22, 0, 0);
            _launchBtn.HorizontalAlignment = HorizontalAlignment.Center;
            _launchBtn.Cursor = Cursors.Hand;
            _launchBtn.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };
            _launchBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                if (_args.Mode == SetupMode.Install)
                {
                    LaunchInstalledApp();
                }
                _exitCode = 0;
                Close();
            };

            _launchBtnText = new TextBlock();
            _launchBtnText.Foreground = Brushes.White;
            _launchBtnText.FontSize = 15;
            _launchBtnText.FontWeight = FontWeights.SemiBold;
            _launchBtnText.HorizontalAlignment = HorizontalAlignment.Center;
            _launchBtnText.VerticalAlignment = VerticalAlignment.Center;
            _launchBtn.Child = _launchBtnText;
            panel.Children.Add(_launchBtn);

            _finishCloseBtn = new Border();
            _finishCloseBtn.CornerRadius = new CornerRadius(8);
            _finishCloseBtn.Padding = new Thickness(14, 5, 14, 5);
            _finishCloseBtn.Margin = new Thickness(0, 8, 0, 0);
            _finishCloseBtn.HorizontalAlignment = HorizontalAlignment.Center;
            _finishCloseBtn.Cursor = Cursors.Hand;
            _finishCloseBtn.Background = Brushes.Transparent;
            _finishCloseBtn.Visibility = (_args.Mode == SetupMode.Install) ? Visibility.Visible : Visibility.Collapsed;
            _finishCloseBtn.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };
            _finishCloseBtn.MouseEnter += delegate
            {
                if (_palette != null) _finishCloseBtn.Background = new SolidColorBrush(_palette.GhostHoverBg);
            };
            _finishCloseBtn.MouseLeave += delegate
            {
                _finishCloseBtn.Background = Brushes.Transparent;
            };
            _finishCloseBtn.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                _exitCode = 0;
                Close();
            };

            _finishCloseBtnText = new TextBlock();
            _finishCloseBtnText.FontSize = 12.2;
            _finishCloseBtn.Child = _finishCloseBtnText;
            panel.Children.Add(_finishCloseBtn);

            return panel;
        }

        private static System.Windows.Shapes.Path CreateShieldPath(Brush fill, double size)
        {
            System.Windows.Shapes.Path p = new System.Windows.Shapes.Path();
            p.Data = Geometry.Parse("M 6,0.5 L 11.2,2.4 L 11.2,6.5 C 11.2,9.8 8.9,12.4 6,13.5 C 3.1,12.4 0.8,9.8 0.8,6.5 L 0.8,2.4 Z");
            p.Fill = fill;
            p.Width = size;
            p.Height = size;
            p.Stretch = Stretch.Uniform;
            p.VerticalAlignment = VerticalAlignment.Center;
            return p;
        }

        public void ApplyTheme(ThemePalette p)
        {
            _palette = p;
            _isDark = p.IsDark;
            _cardShadow.Opacity = p.IsDark ? 0.56 : 0.20;

            _cardBorder.Background = new LinearGradientBrush(p.CardBgTop, p.CardBgBottom, 90);
            _cardBorder.BorderBrush = new SolidColorBrush(p.CardBorder);
            _topHairline.Background = new SolidColorBrush(p.TopSpecular);

            _glowSapphire.Opacity = p.IsDark ? 1.0 : 0.65;
            _glowGold.Opacity = p.IsDark ? 1.0 : 0.72;

            _topBrandText.Foreground = new SolidColorBrush(p.TextSecondary);
            _topModePill.Background = new SolidColorBrush(p.AccentSoftBg);
            _topModeText.Foreground = new SolidColorBrush(p.AccentText);

            _langBtnText.Foreground = new SolidColorBrush(p.TextSecondary);
            _themeIcon.Data = Geometry.Parse(
                p.IsDark
                    ? "M 7,1.5 L 7,0 M 7,14 L 7,12.5 M 1.5,7 L 0,7 M 14,7 L 12.5,7 M 3.1,3.1 L 2,2 M 12,12 L 10.9,10.9 M 10.9,3.1 L 12,2 M 2,12 L 3.1,10.9 M 10,7 A 3,3 0 1 1 4,7 A 3,3 0 1 1 10,7 Z"
                    : "M 10.8,8.8 A 5.2,5.2 0 0 1 4.2,2.2 A 5.4,5.4 0 1 0 10.8,8.8 Z");
            _themeIcon.Stroke = new SolidColorBrush(p.TextSecondary);
            _minIcon.Stroke = new SolidColorBrush(p.TextSecondary);
            _closeIcon.Stroke = new SolidColorBrush(p.TextSecondary);

            _heroTitle.Foreground = new SolidColorBrush(p.TextPrimary);
            _heroSubtitle.Foreground = new SolidColorBrush(p.TextSecondary);
            _versionPill.Background = new SolidColorBrush(p.AccentSoftBg);
            _versionPill.BorderBrush = new SolidColorBrush(p.AccentSoftBorder);
            _versionPillText.Foreground = new SolidColorBrush(p.AccentText);

            _upgradeBanner.Background = new SolidColorBrush(p.SuccessSoftBg);
            _upgradeBanner.BorderBrush = new SolidColorBrush(p.SuccessSoftBorder);
            _upgradeBannerText.Foreground = new SolidColorBrush(p.Success);

            _warningBanner.Background = new SolidColorBrush(p.WarningBg);
            _warningBanner.BorderBrush = new SolidColorBrush(p.WarningBorder);
            _warningText.Foreground = new SolidColorBrush(p.WarningText);
            _closeRunningAppBtn.Background = new SolidColorBrush(p.Accent);
            _closeRunningAppBtnText.Foreground = Brushes.White;

            _uninstInfoCard.Background = new SolidColorBrush(p.PanelBg);
            _uninstInfoCard.BorderBrush = new SolidColorBrush(p.PanelBorder);
            _uninstPathLabel.Foreground = new SolidColorBrush(p.TextMuted);
            _uninstPathValue.Foreground = new SolidColorBrush(p.TextPrimary);
            _deleteAppDataCheck.ApplyTheme(p);
            _deleteAppDataHint.Foreground = new SolidColorBrush(p.TextMuted);

            _cancelUninstBtn.Background = new SolidColorBrush(p.PanelBg);
            _cancelUninstBtn.BorderBrush = new SolidColorBrush(p.PanelBorder);
            _cancelUninstBtnText.Foreground = new SolidColorBrush(p.TextPrimary);

            RefreshPrimaryButtonBrush(false);

            if (_args.Mode == SetupMode.Install)
            {
                _drawerToggleText.Foreground = new SolidColorBrush(p.AccentText);
                _drawerChevron.Stroke = new SolidColorBrush(p.AccentText);
                _drawerSummaryHint.Foreground = new SolidColorBrush(p.TextMuted);

                _optionsDrawer.Background = new SolidColorBrush(p.PanelBg);
                _optionsDrawer.BorderBrush = new SolidColorBrush(p.PanelBorder);
                _locLabel.Foreground = new SolidColorBrush(p.TextPrimary);
                _diskSpaceText.Foreground = new SolidColorBrush(p.TextMuted);
                _pathInputShell.Background = new SolidColorBrush(p.InputBg);
                _pathInputShell.BorderBrush = new SolidColorBrush(p.InputBorder);
                _pathTextBox.Foreground = new SolidColorBrush(p.TextPrimary);
                _pathTextBox.CaretBrush = new SolidColorBrush(p.Accent);

                _browseBtn.Background = new SolidColorBrush(p.PanelBg);
                _browseBtn.BorderBrush = new SolidColorBrush(p.InputBorder);
                _browseBtnText.Foreground = new SolidColorBrush(p.TextPrimary);

                _scopeLabel.Foreground = new SolidColorBrush(p.TextPrimary);
                _scopeTrack.Background = new SolidColorBrush(p.SegmentTrackBg);
                RefreshScopeSegments();

                _chkDesktop.ApplyTheme(p);
                _chkStartMenu.ApplyTheme(p);
                _chkAutoStart.ApplyTheme(p);
            }

            // Progress theme
            _progTitle.Foreground = new SolidColorBrush(p.TextPrimary);
            _progStageText.Foreground = new SolidColorBrush(p.TextSecondary);
            _progPercentText.Foreground = new SolidColorBrush(p.AccentText);
            _progTrack.Background = new SolidColorBrush(p.TrackBg);
            _progTargetText.Foreground = new SolidColorBrush(p.TextMuted);

            for (int i = 0; i < 3; i++)
            {
                _featureCards[i].Background = new SolidColorBrush(p.PanelBg);
                _featureCards[i].BorderBrush = new SolidColorBrush(p.PanelBorder);
                _featureCardTitles[i].Foreground = new SolidColorBrush(p.TextPrimary);
                _featureCardDescs[i].Foreground = new SolidColorBrush(p.TextMuted);
            }
            RefreshMilestoneDots();

            // Complete theme
            _doneTitle.Foreground = new SolidColorBrush(p.TextPrimary);
            _doneSubtitle.Foreground = new SolidColorBrush(p.TextSecondary);
            _donePathPill.Background = new SolidColorBrush(p.PanelBg);
            _donePathPill.BorderBrush = new SolidColorBrush(p.PanelBorder);
            _donePathText.Foreground = new SolidColorBrush(p.TextSecondary);
            _launchBtn.Background = new LinearGradientBrush(
                Color.FromRgb(0x2E, 0x88, 0xFF),
                Color.FromRgb(0x16, 0x77, 0xFF),
                90);
            _launchBtn.Effect = new DropShadowEffect
            {
                Color = Color.FromRgb(0x16, 0x77, 0xFF),
                BlurRadius = 18,
                ShadowDepth = 4,
                Opacity = 0.34
            };
            _finishCloseBtnText.Foreground = new SolidColorBrush(p.TextMuted);
        }

        private void RefreshPrimaryButtonBrush(bool hovered)
        {
            if (_palette == null) return;
            if (_args.Mode == SetupMode.Uninstall)
            {
                Color c1 = hovered ? Color.FromRgb(0xF8, 0x71, 0x71) : Color.FromRgb(0xF4, 0x3F, 0x5E);
                Color c2 = hovered ? Color.FromRgb(0xEF, 0x44, 0x44) : Color.FromRgb(0xDC, 0x26, 0x26);
                _primaryBtn.Background = new LinearGradientBrush(c1, c2, 90);
                _primaryBtn.Effect = new DropShadowEffect
                {
                    Color = Color.FromRgb(0xEF, 0x44, 0x44),
                    BlurRadius = 16,
                    ShadowDepth = 3,
                    Opacity = 0.32
                };
            }
            else
            {
                Color c1 = hovered ? Color.FromRgb(0x47, 0x97, 0xFF) : Color.FromRgb(0x2E, 0x88, 0xFF);
                Color c2 = hovered ? Color.FromRgb(0x1C, 0x7D, 0xFF) : Color.FromRgb(0x16, 0x77, 0xFF);
                _primaryBtn.Background = new LinearGradientBrush(c1, c2, 90);
                _primaryBtn.Effect = new DropShadowEffect
                {
                    Color = Color.FromRgb(0x16, 0x77, 0xFF),
                    BlurRadius = 18,
                    ShadowDepth = 4,
                    Opacity = hovered ? 0.44 : 0.32
                };
            }
        }

        private void RefreshScopeSegments()
        {
            if (_palette == null || _args.Mode != SetupMode.Install) return;
            bool userActive = !_isAllUsers;

            _scopeUserBtn.Background = userActive ? new SolidColorBrush(_palette.SegmentActiveBg) : Brushes.Transparent;
            _scopeUserBtn.BorderBrush = userActive ? new SolidColorBrush(_palette.SegmentActiveBorder) : Brushes.Transparent;
            _scopeUserText.Foreground = new SolidColorBrush(userActive ? _palette.AccentText : _palette.TextSecondary);

            _scopeAllBtn.Background = _isAllUsers ? new SolidColorBrush(_palette.SegmentActiveBg) : Brushes.Transparent;
            _scopeAllBtn.BorderBrush = _isAllUsers ? new SolidColorBrush(_palette.SegmentActiveBorder) : Brushes.Transparent;
            _scopeAllText.Foreground = new SolidColorBrush(_isAllUsers ? _palette.AccentText : _palette.TextSecondary);
            _scopeAllShield.Fill = new SolidColorBrush(_isAllUsers ? _palette.AccentText : _palette.TextMuted);

            bool needsElevation = _isAllUsers && !_isAdmin;
            _primaryBtnShield.Visibility = needsElevation ? Visibility.Visible : Visibility.Collapsed;
        }

        private void SetInstallScope(bool allUsers)
        {
            if (_isAllUsers == allUsers) return;
            _isAllUsers = allUsers;
            if (!_userEditedPath)
            {
                _pathTextBox.Text = _isAllUsers ? DefaultPerMachineDir() : DefaultPerUserDir();
                _userEditedPath = false;
            }
            RefreshScopeSegments();
            UpdateUpgradeBanner();
            UpdatePrimaryButtonLabel();
            UpdateSummaryHint();
            UpdateDiskSpaceInfo();
        }

        public void SetDrawerOpen(bool open, bool animate = true)
        {
            if (_args.Mode != SetupMode.Install) return;
            _drawerOpen = open;
            _optionsDrawer.BeginAnimation(UIElement.OpacityProperty, null);
            _optionsDrawer.Visibility = _drawerOpen ? Visibility.Visible : Visibility.Collapsed;
            _drawerSummaryHint.Visibility = _drawerOpen ? Visibility.Collapsed : Visibility.Visible;
            RotateTransform rt = _drawerChevron.RenderTransform as RotateTransform;
            if (rt != null)
            {
                rt.BeginAnimation(RotateTransform.AngleProperty, null);
                if (animate)
                {
                    DoubleAnimation rotAnim = new DoubleAnimation(_drawerOpen ? 180 : 0, TimeSpan.FromMilliseconds(180));
                    rt.BeginAnimation(RotateTransform.AngleProperty, rotAnim);
                }
                else
                {
                    rt.Angle = _drawerOpen ? 180 : 0;
                }
            }
            if (_drawerOpen && animate)
            {
                _optionsDrawer.Opacity = 0;
                DoubleAnimation fade = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(180));
                _optionsDrawer.BeginAnimation(UIElement.OpacityProperty, fade);
            }
            else
            {
                _optionsDrawer.Opacity = 1.0;
            }
        }

        private void ToggleCustomDrawer()
        {
            SetDrawerOpen(!_drawerOpen);
        }

        public void SetLanguage(bool zh)
        {
            _isZh = zh;
            ApplyLocalization();
            UpdateDiskSpaceInfo();
        }

        private void ApplyLocalization()
        {
            _topBrandText.Text = _args.ProductName;
            _langBtnText.Text = _isZh ? "EN" : "\u4E2D\u6587";
            _versionPillText.Text = string.Format("v{0} \u00B7 64-bit", _args.Version);

            if (_args.Mode == SetupMode.Uninstall)
            {
                _topModeText.Text = _isZh ? "\u5378\u8F7D\u7A0B\u5E8F" : "Uninstaller";
                _heroTitle.Text = _isZh
                    ? string.Format("\u5378\u8F7D {0}", _args.ProductName)
                    : string.Format("Uninstall {0}", _args.ProductName);
                _heroSubtitle.Text = _isZh
                    ? "\u4F01\u4E1A\u667A\u80FD\u534F\u540C\u684C\u9762\u7AEF"
                    : "Enterprise Intelligent Collaboration Desktop";
                _uninstPathLabel.Text = _isZh ? "\u5F53\u524D\u5B89\u88C5\u4F4D\u7F6E" : "Installed Location";
                _deleteAppDataCheck.Text = _isZh
                    ? "\u540C\u65F6\u6E05\u9664\u672C\u5730\u8FDE\u63A5\u914D\u7F6E\u3001\u4F1A\u8BDD\u51ED\u636E\u4E0E\u7F13\u5B58\u6570\u636E"
                    : "Also delete local connection config, sessions & cache";
                _deleteAppDataHint.Text = _isZh
                    ? "\u4FDD\u6301\u672A\u52FE\u9009\u53EF\u5728\u4E0B\u6B21\u91CD\u65B0\u5B89\u88C5\u65F6\u81EA\u52A8\u6062\u590D\u4F01\u4E1A\u670D\u52A1\u8FDE\u63A5\u4E0E\u5DE5\u4F5C\u533A\u6388\u6743\u3002"
                    : "Leave unchecked to keep your server settings and workspace authorizations for future reinstalls.";
                _cancelUninstBtnText.Text = _isZh ? "\u4FDD\u7559\u5E94\u7528" : "Keep App";
                _primaryBtnText.Text = _isZh ? "\u786E\u8BA4\u5378\u8F7D" : "Uninstall";
                _primaryBtnShield.Visibility = (_isAllUsers && !_isAdmin) ? Visibility.Visible : Visibility.Collapsed;

                _progTitle.Text = _isZh
                    ? string.Format("\u6B63\u5728\u5378\u8F7D {0}\u2026", _args.ProductName)
                    : string.Format("Uninstalling {0}\u2026", _args.ProductName);
                _stepLabels[0].Text = _isZh ? "\u8FDB\u7A0B\u68C0\u6D4B" : "Check App";
                _stepLabels[1].Text = _isZh ? "\u79FB\u9664\u7EC4\u4EF6" : "Remove Files";
                _stepLabels[2].Text = _isZh ? "\u6E05\u7406\u6CE8\u518C\u9879" : "Clean Registry";

                _doneTitle.Text = _isZh
                    ? string.Format("{0} \u5DF2\u5378\u8F7D\u5B8C\u6210", _args.ProductName)
                    : string.Format("{0} Uninstalled", _args.ProductName);
                _doneSubtitle.Text = _isZh
                    ? "\u6240\u6709\u7A0B\u5E8F\u7EC4\u4EF6\u4E0E\u7CFB\u7EDF\u5FEB\u6377\u65B9\u5F0F\u5747\u5DF2\u4ECE\u5F53\u524D\u8BBE\u5907\u5E72\u51C0\u79FB\u9664\u3002"
                    : "All application files and shortcuts have been cleanly removed from your device.";
                _launchBtnText.Text = _isZh ? "\u5B8C\u6210" : "Done";
                return;
            }

            _topModeText.Text = _isZh ? "\u4F01\u4E1A\u5B89\u88C5\u7A0B\u5E8F" : "Enterprise Installer";
            _heroTitle.Text = _args.ProductName;
            _heroSubtitle.Text = _isZh
                ? "\u4F01\u4E1A\u667A\u80FD\u534F\u540C\u684C\u9762\u7AEF"
                : "Enterprise Intelligent Collaboration Desktop";

            UpdateUpgradeBanner();
            UpdatePrimaryButtonLabel();

            _drawerToggleText.Text = _isZh ? "\u81EA\u5B9A\u4E49\u9009\u9879" : "Custom Options";
            _locLabel.Text = _isZh ? "\u5B89\u88C5\u4F4D\u7F6E" : "Install Location";
            _browseBtnText.Text = _isZh ? "\u6D4F\u89C8\u2026" : "Browse\u2026";
            _scopeLabel.Text = _isZh ? "\u5B89\u88C5\u8303\u56F4" : "Install Scope";
            _scopeUserText.Text = _isZh
                ? "\u5F53\u524D\u7528\u6237\uFF08\u63A8\u8350 \u00B7 \u514D\u7BA1\u7406\u5458\uFF09"
                : "Current User (Recommended)";
            _scopeAllText.Text = _isZh
                ? "\u6240\u6709\u7528\u6237\uFF08\u9700\u7BA1\u7406\u5458\u6743\u9650\uFF09"
                : "All Users (Admin Required)";
            _chkDesktop.Text = _isZh ? "\u684C\u9762\u5FEB\u6377\u65B9\u5F0F" : "Desktop shortcut";
            _chkStartMenu.Text = _isZh ? "\u5F00\u59CB\u83DC\u5355\u56FE\u6807" : "Start Menu";
            _chkAutoStart.Text = _isZh ? "\u5F00\u673A\u81EA\u52A8\u542F\u52A8" : "Launch at sign-in";
            UpdateSummaryHint();

            _progTitle.Text = _isZh
                ? string.Format("\u6B63\u5728\u5B89\u88C5 {0}\u2026", _args.ProductName)
                : string.Format("Installing {0}\u2026", _args.ProductName);
            _stepLabels[0].Text = _isZh ? "\u73AF\u5883\u6821\u9A8C" : "Preflight";
            _stepLabels[1].Text = _isZh ? "\u6838\u5FC3\u7EC4\u4EF6\u90E8\u7F72" : "Core Runtime";
            _stepLabels[2].Text = _isZh ? "\u7CFB\u7EDF\u96C6\u6210" : "Integration";

            _featureCardTitles[0].Text = _isZh ? "\u4F01\u4E1A\u5B89\u5168\u76F4\u8FDE" : "Enterprise SSO";
            _featureCardDescs[0].Text = _isZh
                ? "\u7EDF\u4E00\u8EAB\u4EFD\u9274\u6743\u4E0E\u6A21\u578B\u5206\u7EA7\u6388\u6743\u7BA1\u63A7"
                : "Centralized auth & fine-grained model governance";
            _featureCardTitles[1].Text = _isZh ? "\u672C\u5730\u5DE5\u4F5C\u533A\u96A7\u9053" : "Workspace Tunnel";
            _featureCardDescs[1].Text = _isZh
                ? "\u6388\u6743\u76EE\u5F55\u6C99\u7BB1\u4E0E\u672C\u5730\u7EC8\u7AEF\u5B89\u5168\u534F\u540C"
                : "Sandboxed local folders & secure terminal bridge";
            _featureCardTitles[2].Text = _isZh ? "\u4E13\u5BB6\u667A\u80FD\u4F53\u77E9\u9635" : "Expert Agents";
            _featureCardDescs[2].Text = _isZh
                ? "\u591A\u4E13\u5BB6\u56E2\u961F\u534F\u4F5C\u4E0E\u4F01\u4E1A\u77E5\u8BC6\u5E93\u5F15\u64CE"
                : "Multi-agent expert teams & enterprise knowledge";

            _doneTitle.Text = _isZh
                ? string.Format("{0} \u5DF2\u5B89\u88C5\u5B8C\u6210", _args.ProductName)
                : string.Format("{0} is Ready", _args.ProductName);
            _doneSubtitle.Text = _isZh
                ? "\u684C\u9762\u5BA2\u6237\u7AEF\u5DF2\u90E8\u7F72\u5C31\u7EEA\uFF0C\u5373\u523B\u8FDE\u63A5\u4F01\u4E1A\u670D\u52A1\u5F00\u542F\u667A\u80FD\u534F\u540C\u3002"
                : "Desktop client deployed cleanly. Launch now to connect to your enterprise workspace.";
            _launchBtnText.Text = _isZh
                ? string.Format("\u7ACB\u5373\u542F\u52A8 {0}", _args.ProductName)
                : string.Format("Launch {0}", _args.ProductName);
            _finishCloseBtnText.Text = _isZh ? "\u5B8C\u6210\u5E76\u9000\u51FA" : "Finish & Close";

            UpdatePhaseStageCopy();
        }

        private bool IsUpgradeCurrentScope()
        {
            return _isAllUsers ? _hasExistingPerMachine : _hasExistingPerUser;
        }

        private void UpdateUpgradeBanner()
        {
            if (_args.Mode != SetupMode.Install) return;
            if (IsUpgradeCurrentScope())
            {
                _upgradeBanner.Visibility = Visibility.Visible;
                _upgradeBannerText.Text = _isZh
                    ? "\u2713 \u68C0\u6D4B\u5230\u5DF2\u5B89\u88C5\u7248\u672C \u00B7 \u5C06\u5E73\u6ED1\u8986\u76D6\u5347\u7EA7\u5E76\u4FDD\u7559\u6240\u6709\u4E2A\u4EBA\u914D\u7F6E"
                    : "\u2713 Existing installation detected \u00B7 In-place upgrade preserves your settings";
            }
            else
            {
                _upgradeBanner.Visibility = Visibility.Collapsed;
            }
        }

        private void UpdatePrimaryButtonLabel()
        {
            if (_args.Mode != SetupMode.Install) return;
            if (IsUpgradeCurrentScope())
            {
                _primaryBtnText.Text = _isZh ? "\u7ACB\u5373\u5347\u7EA7" : "Upgrade Now";
            }
            else
            {
                _primaryBtnText.Text = _isZh ? "\u7ACB\u5373\u5B89\u88C5" : "Install Now";
            }
        }

        private void UpdateSummaryHint()
        {
            if (_args.Mode != SetupMode.Install || _drawerSummaryHint == null) return;
            string scopeTxt = _isAllUsers
                ? (_isZh ? "\u6240\u6709\u7528\u6237" : "All users")
                : (_isZh ? "\u5F53\u524D\u7528\u6237\u514D\u6743\u9650" : "Current user");
            string deskTxt = _chkDesktop.IsChecked
                ? (_isZh ? "\u521B\u5EFA\u684C\u9762\u5FEB\u6377\u65B9\u5F0F" : "Desktop shortcut")
                : (_isZh ? "\u4E0D\u521B\u5EFA\u684C\u9762\u56FE\u6807" : "No desktop shortcut");
            _drawerSummaryHint.Text = string.Format("{0} \u00B7 {1}", scopeTxt, deskTxt);
        }

        private long GetFreeSpaceBytesForPath(string rawPath)
        {
            try
            {
                if (string.IsNullOrEmpty(rawPath)) return -1;
                string full = System.IO.Path.GetFullPath(rawPath.Trim());
                string root = System.IO.Path.GetPathRoot(full);
                if (string.IsNullOrEmpty(root)) return -1;
                DriveInfo di = new DriveInfo(root);
                if (di.IsReady)
                {
                    return di.AvailableFreeSpace;
                }
            }
            catch { }
            return -1;
        }

        private void UpdateDiskSpaceInfo()
        {
            if (_args.Mode != SetupMode.Install || _diskSpaceText == null || _pathTextBox == null) return;
            double reqMb = Math.Max(80.0, _args.EstimatedKb / 1024.0);
            long freeBytes = GetFreeSpaceBytesForPath(_pathTextBox.Text);
            if (freeBytes >= 0)
            {
                double freeGb = freeBytes / (1024.0 * 1024.0 * 1024.0);
                _diskSpaceText.Text = _isZh
                    ? string.Format("\u9700 ~{0:0} MB \u00B7 \u53EF\u7528 {1:0.0} GB", reqMb, freeGb)
                    : string.Format("Requires ~{0:0} MB \u00B7 {1:0.0} GB free", reqMb, freeGb);
                bool low = freeBytes < (_args.EstimatedKb * 1024L + 50L * 1024L * 1024L);
                if (_palette != null)
                {
                    _diskSpaceText.Foreground = new SolidColorBrush(low ? _palette.Danger : _palette.TextMuted);
                }
            }
            else
            {
                _diskSpaceText.Text = _isZh
                    ? string.Format("\u9884\u8BA1\u5360\u7528 ~{0:0} MB", reqMb)
                    : string.Format("Requires ~{0:0} MB", reqMb);
            }
        }

        private void BrowseInstallFolder()
        {
            IntPtr hwnd = new WindowInteropHelper(this).Handle;
            string title = _isZh ? "\u9009\u62E9 ZERON \u85AA\u83AB\u6101 \u5B89\u88C5\u76EE\u5F55" : "Select Installation Folder";
            string picked = NativeFolderPicker.PickFolder(hwnd, _pathTextBox.Text, title);
            if (!string.IsNullOrEmpty(picked))
            {
                _pathTextBox.Text = NormalizeChosenFolder(picked);
                _userEditedPath = true;
            }
        }

        private string NormalizeChosenFolder(string rawFolder)
        {
            string trimmed = (rawFolder ?? "").Trim().TrimEnd('\\', '/');
            if (string.IsNullOrEmpty(trimmed))
            {
                return _isAllUsers ? DefaultPerMachineDir() : DefaultPerUserDir();
            }
            string leaf = System.IO.Path.GetFileName(trimmed) ?? "";
            bool hasBrandLeaf =
                leaf.IndexOf("zeron", StringComparison.OrdinalIgnoreCase) >= 0 ||
                leaf.IndexOf("\u85AA\u83AB\u6101", StringComparison.OrdinalIgnoreCase) >= 0;
            if (!hasBrandLeaf)
            {
                string subName = _isAllUsers ? _args.ProductName : _args.PackageSlug;
                return System.IO.Path.Combine(trimmed, subName);
            }
            return trimmed;
        }

        private bool ValidateTargetInstallPath(out string safeDir, out string errorMsg)
        {
            safeDir = "";
            errorMsg = "";
            string candidate = (_pathTextBox.Text ?? "").Trim();
            if (string.IsNullOrEmpty(candidate))
            {
                errorMsg = _isZh ? "\u8BF7\u8F93\u5165\u6709\u6548\u7684\u5B89\u88C5\u8DEF\u5F84\u3002" : "Please enter a valid installation folder.";
                return false;
            }
            try
            {
                string full = System.IO.Path.GetFullPath(candidate).TrimEnd('\\', '/');
                string root = (System.IO.Path.GetPathRoot(full) ?? "").TrimEnd('\\', '/');
                if (string.Equals(full, root, StringComparison.OrdinalIgnoreCase))
                {
                    full = NormalizeChosenFolder(full + "\\");
                }
                string winDir = (Environment.GetFolderPath(Environment.SpecialFolder.Windows) ?? "").TrimEnd('\\', '/');
                string pf64 = (Environment.GetEnvironmentVariable("ProgramW6432") ?? "").TrimEnd('\\', '/');
                string pf86 = (Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86) ?? "").TrimEnd('\\', '/');
                if (string.Equals(full, winDir, StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(full, pf64, StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(full, pf86, StringComparison.OrdinalIgnoreCase))
                {
                    full = NormalizeChosenFolder(full);
                }

                long freeBytes = GetFreeSpaceBytesForPath(full);
                long neededBytes = _args.EstimatedKb * 1024L + 40L * 1024L * 1024L;
                if (freeBytes >= 0 && freeBytes < neededBytes)
                {
                    errorMsg = _isZh
                        ? "\u76EE\u6807\u78C1\u76D8\u53EF\u7528\u7A7A\u95F4\u4E0D\u8DB3\uFF0C\u8BF7\u66F4\u6362\u5176\u4ED6\u78C1\u76D8\u6216\u6E05\u7406\u7A7A\u95F4\u3002"
                        : "Insufficient free disk space on the selected drive.";
                    return false;
                }
                safeDir = full;
                return true;
            }
            catch
            {
                errorMsg = _isZh ? "\u5B89\u88C5\u8DEF\u5F84\u683C\u5F0F\u65E0\u6548\uFF0C\u8BF7\u91CD\u65B0\u9009\u62E9\u3002" : "Invalid installation folder path.";
                return false;
            }
        }

        private List<Process> FindRunningTargetProcesses(string targetDir)
        {
            List<Process> matches = new List<Process>();
            string exeStem = System.IO.Path.GetFileNameWithoutExtension(_args.ExeName);
            if (string.IsNullOrEmpty(exeStem)) return matches;

            string normDir = "";
            try
            {
                if (!string.IsNullOrEmpty(targetDir))
                {
                    normDir = System.IO.Path.GetFullPath(targetDir).TrimEnd('\\') + "\\";
                }
            }
            catch { }

            Process[] procs;
            try
            {
                procs = Process.GetProcessesByName(exeStem);
            }
            catch
            {
                return matches;
            }

            foreach (Process proc in procs)
            {
                try
                {
                    string modPath = proc.MainModule != null ? proc.MainModule.FileName : "";
                    if (string.IsNullOrEmpty(normDir) ||
                        string.IsNullOrEmpty(modPath) ||
                        modPath.StartsWith(normDir, StringComparison.OrdinalIgnoreCase))
                    {
                        matches.Add(proc);
                        continue;
                    }
                }
                catch
                {
                    // Process might be elevated; include conservatively so we prompt cleanly
                    matches.Add(proc);
                    continue;
                }
                proc.Dispose();
            }
            return matches;
        }

        private void ShowWarning(string message, bool showCloseAppAction)
        {
            _warningText.Text = message;
            _closeRunningAppBtnText.Text = _isZh ? "\u5173\u95ED\u5E76\u7EE7\u7EED" : "Close & Continue";
            _closeRunningAppBtn.Visibility = showCloseAppAction ? Visibility.Visible : Visibility.Collapsed;
            _warningBanner.Visibility = Visibility.Visible;
        }

        private void HideWarning()
        {
            _warningBanner.Visibility = Visibility.Collapsed;
            _closeRunningAppBtn.Visibility = Visibility.Collapsed;
        }

        private void CloseRunningAppAndProceed()
        {
            string checkDir = (_args.Mode == SetupMode.Uninstall) ? _activeTargetDir : _pathTextBox.Text;
            List<Process> running = FindRunningTargetProcesses(checkDir);
            foreach (Process p in running)
            {
                try
                {
                    if (!p.HasExited)
                    {
                        p.CloseMainWindow();
                    }
                }
                catch { }
            }
            Thread.Sleep(500);
            foreach (Process p in running)
            {
                try
                {
                    if (!p.HasExited)
                    {
                        p.Kill();
                        p.WaitForExit(3000);
                    }
                }
                catch { }
                finally
                {
                    p.Dispose();
                }
            }
            HideWarning();
            OnPrimaryActionClicked();
        }

        private void OnPrimaryActionClicked()
        {
            if (_workerRunning) return;
            HideWarning();

            if (_args.Mode == SetupMode.Install)
            {
                string safeDir;
                string err;
                if (!ValidateTargetInstallPath(out safeDir, out err))
                {
                    if (!_drawerOpen) SetDrawerOpen(true);
                    ShowWarning(err, false);
                    return;
                }
                _pathTextBox.Text = safeDir;
                _activeTargetDir = safeDir;
            }

            List<Process> running = FindRunningTargetProcesses(_activeTargetDir);
            if (running.Count > 0)
            {
                foreach (Process p in running) p.Dispose();
                ShowWarning(
                    _isZh
                        ? string.Format("{0} \u6B63\u5728\u540E\u53F0\u8FD0\u884C\uFF0C\u8BF7\u5148\u9000\u51FA\u5E94\u7528\u6216\u70B9\u51FB\u53F3\u4FA7\u81EA\u52A8\u5173\u95ED\u3002", _args.ProductName)
                        : string.Format("{0} is currently running. Close it first or click Close & Continue.", _args.ProductName),
                    true);
                return;
            }

            StartBackgroundWorker();
        }

        private void StartBackgroundWorker()
        {
            CleanupIpcFile();
            _ipcFilePath = System.IO.Path.Combine(
                System.IO.Path.GetTempPath(),
                "zeron-setup-ipc-" + Guid.NewGuid().ToString("N") + ".log");
            try
            {
                File.WriteAllText(_ipcFilePath, "PHASE|prepare\n", new UTF8Encoding(false));
            }
            catch { }

            string workerExe;
            StringBuilder sb = new StringBuilder();
            bool elevate = _isAllUsers && !_isAdmin;

            if (_args.Mode == SetupMode.Install)
            {
                workerExe = _args.InstallerExe;
                sb.Append("/S ");
                sb.Append(_isAllUsers ? "/allusers " : "/currentuser ");
                if (!_chkDesktop.IsChecked)
                {
                    sb.Append("--no-desktop-shortcut ");
                }
                if (!_chkStartMenu.IsChecked)
                {
                    sb.Append("--no-start-menu-shortcut ");
                }
                sb.AppendFormat("--zeron-ipc=\"{0}\" ", _ipcFilePath);
                // NSIS rule: /D= MUST be the very last argument without quotes
                sb.Append("/D=").Append(_activeTargetDir);
            }
            else
            {
                workerExe = _args.UninstallerExe;
                sb.Append(_isAllUsers ? "/allusers " : "/currentuser ");
                sb.Append("/S ");
                if (_deleteAppDataCheck.IsChecked)
                {
                    sb.Append("--delete-app-data ");
                }
                sb.AppendFormat("--zeron-ipc=\"{0}\" ", _ipcFilePath);
                // NSIS rule: _?= MUST be the very last argument without quotes for synchronous in-place execution
                sb.Append("_?=").Append(_activeTargetDir);
            }

            if (string.IsNullOrEmpty(workerExe) || !File.Exists(workerExe))
            {
                ShowWarning(
                    _isZh ? "\u672A\u627E\u5230\u5B89\u88C5\u5F15\u64CE\u53EF\u6267\u884C\u6587\u4EF6\u3002" : "Installer executable not found.",
                    false);
                return;
            }

            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = workerExe;
            psi.Arguments = sb.ToString();
            psi.WorkingDirectory = System.IO.Path.GetTempPath();
            if (elevate)
            {
                psi.UseShellExecute = true;
                psi.Verb = "runas";
            }
            else
            {
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
            }

            try
            {
                _workerProc = Process.Start(psi);
            }
            catch (Win32Exception wex)
            {
                if (wex.NativeErrorCode == 1223)
                {
                    ShowWarning(
                        _isZh
                            ? "\u5DF2\u53D6\u6D88\u7BA1\u7406\u5458\u6743\u9650\u6388\u6743\u3002\u60A8\u53EF\u91CD\u8BD5\uFF0C\u6216\u5728\u300C\u81EA\u5B9A\u4E49\u9009\u9879\u300D\u4E2D\u5207\u6362\u4E3A\u300C\u5F53\u524D\u7528\u6237\u300D\u514D\u6743\u9650\u5B89\u88C5\u3002"
                            : "Administrator elevation was cancelled. Retry or switch to Current User mode (no admin required).",
                        false);
                    return;
                }
                ShowWarning(wex.Message, false);
                return;
            }
            catch (Exception ex)
            {
                ShowWarning(ex.Message, false);
                return;
            }

            _workerRunning = true;
            _closeBtn.Opacity = 0.35;
            _closeBtn.Cursor = Cursors.Arrow;
            _installStartedUtc = DateTime.UtcNow;
            _currentPhase = "prepare";
            _displayedPct = 2.0;
            _targetPct = 10.0;

            SwitchToStage(ViewStage.Progress);
            StartShimmerAnimation();

            _progressTimer = new DispatcherTimer();
            _progressTimer.Interval = TimeSpan.FromMilliseconds(35);
            _progressTimer.Tick += OnProgressTimerTick;
            _progressTimer.Start();
        }

        public void SwitchToStage(ViewStage stage, bool animate = true)
        {
            _stage = stage;
            _readyPanel.BeginAnimation(UIElement.OpacityProperty, null);
            _progressPanel.BeginAnimation(UIElement.OpacityProperty, null);
            _completePanel.BeginAnimation(UIElement.OpacityProperty, null);
            _readyPanel.Opacity = 1.0;
            _progressPanel.Opacity = 1.0;
            _completePanel.Opacity = 1.0;

            _readyPanel.Visibility = (stage == ViewStage.Ready) ? Visibility.Visible : Visibility.Collapsed;
            _progressPanel.Visibility = (stage == ViewStage.Progress) ? Visibility.Visible : Visibility.Collapsed;
            _completePanel.Visibility = (stage == ViewStage.Complete) ? Visibility.Visible : Visibility.Collapsed;

            UIElement active = (stage == ViewStage.Ready)
                ? (UIElement)_readyPanel
                : ((stage == ViewStage.Progress) ? (UIElement)_progressPanel : (UIElement)_completePanel);
            if (animate)
            {
                active.Opacity = 0;
                DoubleAnimation fadeIn = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(200));
                active.BeginAnimation(UIElement.OpacityProperty, fadeIn);
            }

            if (string.IsNullOrEmpty(_activeTargetDir) && _pathTextBox != null)
            {
                _activeTargetDir = _pathTextBox.Text;
            }
            if (stage == ViewStage.Progress)
            {
                _progTargetText.Text = _activeTargetDir;
                UpdateProgressVisuals(_displayedPct);
            }
            else if (stage == ViewStage.Complete)
            {
                _donePathText.Text = _activeTargetDir;
            }
        }

        private void StartShimmerAnimation()
        {
            DoubleAnimation anim = new DoubleAnimation(-90, 520, TimeSpan.FromSeconds(1.45));
            anim.RepeatBehavior = RepeatBehavior.Forever;
            _shimmerTranslate.BeginAnimation(TranslateTransform.XProperty, anim);
        }

        private void ReadIpcMilestones()
        {
            if (string.IsNullOrEmpty(_ipcFilePath) || !File.Exists(_ipcFilePath)) return;
            try
            {
                using (FileStream fs = new FileStream(_ipcFilePath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                using (StreamReader sr = new StreamReader(fs, Encoding.UTF8))
                {
                    string line;
                    while ((line = sr.ReadLine()) != null)
                    {
                        if (line.StartsWith("PHASE|", StringComparison.Ordinal))
                        {
                            _currentPhase = line.Substring(6).Trim();
                        }
                    }
                }
            }
            catch { }
        }

        private long EstimateTargetDirectoryBytes()
        {
            try
            {
                if (string.IsNullOrEmpty(_activeTargetDir) || !Directory.Exists(_activeTargetDir))
                {
                    return 0;
                }
                long sum = 0;
                string[] files = Directory.GetFiles(_activeTargetDir, "*", SearchOption.AllDirectories);
                for (int i = 0; i < files.Length; i++)
                {
                    try
                    {
                        sum += new FileInfo(files[i]).Length;
                    }
                    catch { }
                }
                return sum;
            }
            catch
            {
                return 0;
            }
        }

        private void OnProgressTimerTick(object sender, EventArgs e)
        {
            ReadIpcMilestones();
            double elapsedSec = (DateTime.UtcNow - _installStartedUtc).TotalSeconds;

            if (_args.Mode == SetupMode.Uninstall)
            {
                double asym = 15.0 + 78.0 * (1.0 - Math.Exp(-elapsedSec / 1.8));
                if (_currentPhase == "done") asym = 100.0;
                _targetPct = Math.Max(_targetPct, asym);
            }
            else
            {
                if (_currentPhase == "prepare" || _currentPhase == "check_running")
                {
                    double asym = 8.0 + 74.0 * (1.0 - Math.Exp(-elapsedSec / (_args.HasSidecar ? 14.0 : 4.2)));
                    // Check live unpacked bytes in target dir once CopyFiles starts writing
                    if ((int)(elapsedSec * 10) % 7 == 0)
                    {
                        long written = EstimateTargetDirectoryBytes();
                        long totalExpected = Math.Max(80L * 1024L * 1024L, _args.EstimatedKb * 1024L);
                        if (written > 0)
                        {
                            double diskRatio = Math.Min(0.90, (double)written / (double)totalExpected);
                            asym = Math.Max(asym, 18.0 + diskRatio * 72.0);
                        }
                    }
                    _targetPct = Math.Max(_targetPct, Math.Min(88.0, asym));
                }
                else if (_currentPhase == "sidecar")
                {
                    double asym = 82.0 + 13.0 * (1.0 - Math.Exp(-elapsedSec / 10.0));
                    _targetPct = Math.Max(_targetPct, Math.Min(95.0, asym));
                }
                else if (_currentPhase == "shortcuts")
                {
                    _targetPct = Math.Max(_targetPct, 96.0);
                }
                else if (_currentPhase == "done")
                {
                    _targetPct = 100.0;
                }
            }

            _displayedPct += (_targetPct - _displayedPct) * 0.18;

            if (_workerProc != null && _workerProc.HasExited)
            {
                int code = _workerProc.ExitCode;
                _workerProc.Dispose();
                _workerProc = null;
                _workerRunning = false;
                _closeBtn.Opacity = 1.0;
                _closeBtn.Cursor = Cursors.Hand;

                if (code != 0)
                {
                    _progressTimer.Stop();
                    SwitchToStage(ViewStage.Ready);
                    ShowWarning(
                        _isZh
                            ? string.Format("\u64CD\u4F5C\u672A\u80FD\u5B8C\u6210\uFF08\u9000\u51FA\u7801 {0}\uFF09\uFF0C\u8BF7\u786E\u8BA4\u76EE\u6807\u76EE\u5F55\u672A\u88AB\u5360\u7528\u540E\u91CD\u8BD5\u3002", code)
                            : string.Format("Operation exited with code {0}. Ensure files are not locked and retry.", code),
                        false);
                    return;
                }

                _targetPct = 100.0;
            }

            if (!_workerRunning && _targetPct >= 99.9)
            {
                _displayedPct = Math.Min(100.0, _displayedPct + 6.0);
                UpdateProgressVisuals(_displayedPct);
                if (_displayedPct >= 99.6)
                {
                    _progressTimer.Stop();
                    ApplyAutoStartRegistryPostStep();
                    SwitchToStage(ViewStage.Complete);
                }
                return;
            }

            UpdateProgressVisuals(_displayedPct);
        }

        public void SetPreviewProgress(double pct, string phase)
        {
            _currentPhase = phase;
            _displayedPct = pct;
            _targetPct = pct;
            UpdateProgressVisuals(pct);
        }

        private void UpdateProgressVisuals(double pct)
        {
            double clamped = Math.Max(0.0, Math.Min(100.0, pct));
            _progPercentText.Text = string.Format("{0:0}%", clamped);
            double trackWidth = _progTrack.ActualWidth > 10 ? _progTrack.ActualWidth : 482.0;
            _progFill.Width = Math.Max(10.0, trackWidth * (clamped / 100.0));
            UpdatePhaseStageCopy();
            RefreshMilestoneDots();
        }

        private int ActiveStepIndex()
        {
            if (_displayedPct >= 99.5 || _currentPhase == "done") return 3;
            if (_displayedPct >= 86.0 || _currentPhase == "shortcuts") return 2;
            if (_displayedPct >= 14.0 || _currentPhase == "sidecar" || _currentPhase == "extracting") return 1;
            return 0;
        }

        private void UpdatePhaseStageCopy()
        {
            if (_progStageText == null) return;
            int step = ActiveStepIndex();
            if (_args.Mode == SetupMode.Uninstall)
            {
                if (step == 0) _progStageText.Text = _isZh ? "\u6B63\u5728\u68C0\u67E5\u8FD0\u884C\u8FDB\u7A0B\u4E0E\u6587\u4EF6\u53E5\u67C4\u2026" : "Checking running processes & file handles\u2026";
                else if (step == 1) _progStageText.Text = _isZh ? "\u6B63\u5728\u79FB\u9664\u5E94\u7528\u7A0B\u5E8F\u7EC4\u4EF6\u4E0E\u8FD0\u884C\u65F6\u76EE\u5F55\u2026" : "Removing application files & runtime directories\u2026";
                else _progStageText.Text = _isZh ? "\u6B63\u5728\u6E05\u7406\u7CFB\u7EDF\u5FEB\u6377\u65B9\u5F0F\u4E0E\u6CE8\u518C\u8868\u9879\u2026" : "Cleaning system shortcuts & registry entries\u2026";
                return;
            }

            if (_currentPhase == "sidecar")
            {
                _progStageText.Text = _isZh
                    ? "\u6B63\u5728\u90E8\u7F72\u672C\u5730 Python \u667A\u80FD\u8FD0\u884C\u65F6\u4E0E\u5B57\u8282\u7801\u9884\u70ED\u2026"
                    : "Deploying local Python runtime & bytecode cache\u2026";
            }
            else if (step == 0)
            {
                _progStageText.Text = _isZh
                    ? "\u6B63\u5728\u6821\u9A8C\u5B89\u88C5\u73AF\u5883\u4E0E\u7EC4\u4EF6\u5B8C\u6574\u6027\u2026"
                    : "Verifying installation environment & package integrity\u2026";
            }
            else if (step == 1)
            {
                _progStageText.Text = _isZh
                    ? "\u6B63\u5728\u9AD8\u901F\u89E3\u538B\u684C\u9762\u5F15\u64CE\u4E0E\u5DE5\u4F5C\u533A\u5B89\u5168\u96A7\u9053\u7EC4\u4EF6\u2026"
                    : "Extracting desktop engine & secure workspace tunnel runtime\u2026";
            }
            else
            {
                _progStageText.Text = _isZh
                    ? "\u6B63\u5728\u914D\u7F6E\u7CFB\u7EDF\u6CE8\u518C\u9879\u4E0E\u684C\u9762\u5FEB\u6377\u65B9\u5F0F\u2026"
                    : "Configuring system integration & desktop shortcuts\u2026";
            }
        }

        private void RefreshMilestoneDots()
        {
            if (_palette == null || _stepDots == null) return;
            int active = ActiveStepIndex();
            for (int i = 0; i < 3; i++)
            {
                TextBlock num = _stepDots[i].Child as TextBlock;
                if (i < active)
                {
                    _stepDots[i].Background = new SolidColorBrush(_palette.Success);
                    if (num != null) { num.Text = "\u2713"; num.Foreground = Brushes.White; }
                    _stepLabels[i].Foreground = new SolidColorBrush(_palette.TextPrimary);
                }
                else if (i == active)
                {
                    _stepDots[i].Background = new SolidColorBrush(_palette.Accent);
                    if (num != null) { num.Text = (i + 1).ToString(); num.Foreground = Brushes.White; }
                    _stepLabels[i].Foreground = new SolidColorBrush(_palette.AccentText);
                }
                else
                {
                    _stepDots[i].Background = new SolidColorBrush(_palette.TrackBg);
                    if (num != null)
                    {
                        num.Text = (i + 1).ToString();
                        num.Foreground = new SolidColorBrush(_palette.TextMuted);
                    }
                    _stepLabels[i].Foreground = new SolidColorBrush(_palette.TextMuted);
                }
            }
        }

        private void ApplyAutoStartRegistryPostStep()
        {
            const string runKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
            string valueName = _args.ProductName;
            try
            {
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(runKeyPath, true))
                {
                    if (key == null) return;
                    if (_args.Mode == SetupMode.Uninstall)
                    {
                        key.DeleteValue(valueName, false);
                    }
                    else if (_chkAutoStart != null && _chkAutoStart.IsChecked)
                    {
                        string exePath = System.IO.Path.Combine(_activeTargetDir, _args.ExeName);
                        if (File.Exists(exePath))
                        {
                            key.SetValue(valueName, "\"" + exePath + "\"");
                        }
                    }
                    else if (_chkAutoStart != null && !_chkAutoStart.IsChecked)
                    {
                        key.DeleteValue(valueName, false);
                    }
                }
            }
            catch { }
        }

        private void LaunchInstalledApp()
        {
            try
            {
                string exePath = System.IO.Path.Combine(_activeTargetDir, _args.ExeName);
                if (File.Exists(exePath))
                {
                    ProcessStartInfo psi = new ProcessStartInfo();
                    psi.FileName = exePath;
                    psi.WorkingDirectory = _activeTargetDir;
                    psi.UseShellExecute = true;
                    Process.Start(psi);
                }
            }
            catch { }
        }

        private void CleanupIpcFile()
        {
            try
            {
                if (!string.IsNullOrEmpty(_ipcFilePath) && File.Exists(_ipcFilePath))
                {
                    File.Delete(_ipcFilePath);
                }
            }
            catch { }
        }

        public void RenderScreenshotToFile(string filePath)
        {
            Dispatcher.Invoke(DispatcherPriority.Render, new Action(delegate { }));
            UpdateLayout();
            Dispatcher.Invoke(DispatcherPriority.ContextIdle, new Action(delegate { }));

            double cardW = _cardBorder.ActualWidth > 10 ? _cardBorder.ActualWidth : 540;
            double cardH = _cardBorder.ActualHeight > 10 ? _cardBorder.ActualHeight : 360;
            double pad = 28;
            double totalW = cardW + pad * 2;
            double totalH = cardH + pad * 2;
            int pxW = (int)Math.Round(totalW * 2.0);
            int pxH = (int)Math.Round(totalH * 2.0);

            DrawingVisual dv = new DrawingVisual();
            using (DrawingContext dc = dv.RenderOpen())
            {
                Color backdrop = _isDark ? Color.FromRgb(0x07, 0x0A, 0x12) : Color.FromRgb(0xEB, 0xF1, 0xFA);
                dc.DrawRectangle(new SolidColorBrush(backdrop), null, new Rect(0, 0, totalW, totalH));
                VisualBrush vb = new VisualBrush(_cardBorder);
                vb.Stretch = Stretch.None;
                dc.DrawRectangle(vb, null, new Rect(pad, pad, cardW, cardH));
            }

            RenderTargetBitmap rtb = new RenderTargetBitmap(pxW, pxH, 192, 192, PixelFormats.Pbgra32);
            rtb.Render(dv);

            PngBitmapEncoder enc = new PngBitmapEncoder();
            enc.Frames.Add(BitmapFrame.Create(rtb));
            Directory.CreateDirectory(System.IO.Path.GetDirectoryName(filePath));
            using (FileStream fs = new FileStream(filePath, FileMode.Create, FileAccess.Write))
            {
                enc.Save(fs);
            }
        }
    }

    internal static class Program
    {
        [DllImport("user32.dll")]
        private static extern bool SetForegroundWindow(IntPtr hWnd);

        [DllImport("user32.dll")]
        private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

        [STAThread]
        public static int Main(string[] argv)
        {
            SetupArgs args = SetupArgs.Parse(argv ?? new string[0]);

            if (!string.IsNullOrEmpty(args.SelfTestScreenshotDir))
            {
                RunScreenshotSuite(args);
                return 0;
            }

            string mutexName = @"Local\ZeronXinMoChouSetupUI_" + args.Mode.ToString();
            bool createdNew;
            using (Mutex singleMutex = new Mutex(true, mutexName, out createdNew))
            {
                if (!createdNew)
                {
                    ActivateExistingInstance();
                    return 0;
                }

                Application app = new Application();
                SetupWindow win = new SetupWindow(args);
                app.Run(win);
                return win.ResultExitCode;
            }
        }

        private static void ActivateExistingInstance()
        {
            try
            {
                int selfPid = Process.GetCurrentProcess().Id;
                Process[] peers = Process.GetProcessesByName(Process.GetCurrentProcess().ProcessName);
                for (int i = 0; i < peers.Length; i++)
                {
                    try
                    {
                        if (peers[i].Id != selfPid && peers[i].MainWindowHandle != IntPtr.Zero)
                        {
                            ShowWindow(peers[i].MainWindowHandle, 9);
                            SetForegroundWindow(peers[i].MainWindowHandle);
                            break;
                        }
                    }
                    catch { }
                    finally { peers[i].Dispose(); }
                }
            }
            catch { }
        }

        private static void RunScreenshotSuite(SetupArgs baseArgs)
        {
            string outDir = System.IO.Path.GetFullPath(baseArgs.SelfTestScreenshotDir);
            Directory.CreateDirectory(outDir);

            // 1-6: Install views (Light & Dark, Collapsed & Expanded, Progress, Complete)
            SetupWindow installWin = new SetupWindow(baseArgs);
            installWin.WindowStartupLocation = WindowStartupLocation.Manual;
            installWin.Left = -10000;
            installWin.Top = -10000;
            installWin.Show();

            installWin.SetLanguage(true);
            installWin.ApplyTheme(ThemePalette.Create(false));
            installWin.SetDrawerOpen(false, false);
            installWin.RenderScreenshotToFile(System.IO.Path.Combine(outDir, "01-install-ready-light.png"));

            installWin.SetDrawerOpen(true, false);
            installWin.RenderScreenshotToFile(System.IO.Path.Combine(outDir, "02-install-options-light.png"));

            installWin.ApplyTheme(ThemePalette.Create(true));
            installWin.SetDrawerOpen(false, false);
            installWin.RenderScreenshotToFile(System.IO.Path.Combine(outDir, "03-install-ready-dark.png"));

            installWin.SetDrawerOpen(true, false);
            installWin.RenderScreenshotToFile(System.IO.Path.Combine(outDir, "04-install-options-dark.png"));

            installWin.SwitchToStage(ViewStage.Progress, false);
            installWin.SetPreviewProgress(68.0, "extracting");
            installWin.RenderScreenshotToFile(System.IO.Path.Combine(outDir, "05-install-progress-dark.png"));

            installWin.ApplyTheme(ThemePalette.Create(false));
            installWin.SwitchToStage(ViewStage.Complete, false);
            installWin.RenderScreenshotToFile(System.IO.Path.Combine(outDir, "06-install-complete-light.png"));
            installWin.Close();

            // 7: Uninstall view (Dark)
            SetupArgs unArgs = new SetupArgs();
            unArgs.Mode = SetupMode.Uninstall;
            unArgs.ProductName = baseArgs.ProductName;
            unArgs.Version = baseArgs.Version;
            unArgs.InstDir = @"C:\Users\Administrator\AppData\Local\Programs\zeron-xinmouchou";
            SetupWindow unWin = new SetupWindow(unArgs);
            unWin.WindowStartupLocation = WindowStartupLocation.Manual;
            unWin.Left = -10000;
            unWin.Top = -10000;
            unWin.Show();
            unWin.SetLanguage(true);
            unWin.ApplyTheme(ThemePalette.Create(true));
            unWin.RenderScreenshotToFile(System.IO.Path.Combine(outDir, "07-uninstall-confirm-dark.png"));
            unWin.Close();
        }
    }
}
