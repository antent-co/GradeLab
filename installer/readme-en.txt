GradeLab V1.0.1Beta - Setup Guide
========================================

1. What GradeLab does
GradeLab is a batch grading tool for teachers. It organizes student submissions into a
workspace, grades each submission with an LLM, and generates a PNG report, an Excel score
sheet, and a class summary.

2. Installation steps
1. Choose an install location on the next page. The default is your user folder and does
   not require administrator privileges.
2. Optionally enable "Create a desktop icon".
3. Click Install. When it finishes, you can launch GradeLab directly.
4. To uninstall: Windows Settings > Apps > GradeLab > Uninstall, or use the uninstall
   shortcut in the Start menu.
5. This guide is also installed into the application folder and linked from the Start menu.

3. Antivirus and SmartScreen disclaimer
This installer is not signed with a commercial code-signing certificate. Windows
SmartScreen or some antivirus products may show "Unknown publisher", "Windows protected
your PC", or a risk warning. This is a common false positive for unsigned installers and
does not by itself mean the package is malicious.

Please verify that the installer comes from this project's GitHub Releases page and compare
its SHA-256 value with the one published there. If you trust the source, choose
"More info > Run anyway", or add the installer to your antivirus allow list. If in doubt,
inspect it in an isolated environment instead of disabling antivirus protection.

GradeLab does not upload local files on its own. During grading, only the text of student
submissions is sent to the API endpoint you configure in Settings. LAN grading only listens
on a local port after you explicitly enable it.

4. Data locations
- Settings and templates: %APPDATA%\SmartGrader
- LAN accounts, history, and workspace: %APPDATA%\SmartGrader\lan
- If %APPDATA% is not writable (for example, blocked by security software), settings fall
  back to the "data" folder inside the installation directory.
- The uninstaller keeps these folders by default so you can reinstall without losing data.
  Delete them manually if you want a full cleanup.

5. Requirements
- Windows 10 or Windows 11, 64-bit
- A valid API key configured in Settings before first use

6. Version
V1.0.1Beta (1.0.1Beta)
