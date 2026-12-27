"""Windows ARM64 build (FIT 2.6): make pywebview's Windows window work on .NET 10.

pywebview's folder picker (OpenFolderDialog) reaches into private .NET Framework internals of Windows
Forms when its module loads; they don't exist in .NET 10, so the window could not open. On .NET 10 the
standard FolderBrowserDialog already shows the modern Explorer folder dialog, so use that instead.
Run in the build after installing pywebview:  python desktop/patch_pywebview_dotnet.py [path/to/winforms.py]"""
import sys
from pathlib import Path

if len(sys.argv) > 1:
    target = Path(sys.argv[1])
else:
    import importlib.util
    spec = importlib.util.find_spec("webview")
    target = Path(spec.origin).parent / "platforms" / "winforms.py"
src = target.read_text(encoding="utf-8")
MARK = "# FIT: OpenFolderDialog for .NET 10"
if MARK in src:
    print("already patched:", target)
    sys.exit(0)
start = src.index("class OpenFolderDialog:")
end = src.index("_main_window_created = Event()")
new = f'''class OpenFolderDialog:
    {MARK} (desktop/patch_pywebview_dotnet.py)
    @classmethod
    def show(cls, parent=None, initialDirectory=None, allow_multiple=False, title=None):
        dialog = WinForms.FolderBrowserDialog()
        if initialDirectory:
            dialog.InitialDirectory = initialDirectory
        if title:
            dialog.Description = title
            dialog.UseDescriptionForTitle = True
        dialog.Multiselect = bool(allow_multiple)
        dialog.ShowNewFolderButton = True
        result = dialog.ShowDialog(parent) if parent else dialog.ShowDialog()
        if result == WinForms.DialogResult.OK:
            return tuple(dialog.SelectedPaths) if allow_multiple else (dialog.SelectedPath,)
        return None


'''
src = src[:start] + new + src[end:]
compile(src, str(target), "exec")
target.write_text(src, encoding="utf-8")
print("patched:", target)
