import os
import shutil
import sqlite3
import subprocess
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.build_assets import CSS, JS
from scripts.prepare_agentarts_preview import prepare


@unittest.skipUnless(os.name == 'nt', 'Windows PowerShell launcher')
class AgentArtsLauncherTest(unittest.TestCase):
    def test_background_default_and_foreground_opt_out(self):
        script = r"""
        $ErrorActionPreference = 'Stop'
        function Read-Host {
            $secret = [Security.SecureString]::new()
            $secret.AppendChar('x')
            return $secret
        }
        function Get-NetTCPConnection { if ($global:occupied) { [pscustomobject]@{OwningProcess = 123} } }
        function Wait-Process {
            param($Id, $Timeout)
            if ($Id -ne 123 -or $env:HUOYAN_AGENTARTS_GATEWAY_VERIFIED -ne '1') { throw 'Premature handoff' }
            if (-not $global:timeoutTest) { $global:occupied = $false }
        }
        function Invoke-OfflineProbe { process { $global:LASTEXITCODE = 0 } }
        function Start-TestServer {
            param($Port, [switch]$Background)
            if ($global:occupied -or $env:HUOYAN_AGENTARTS_GATEWAY_VERIFIED -ne '1') { throw 'Unsafe startup' }
            Write-Output "server=$Port background=$Background"
        }
        Set-Alias -Name (Join-Path $PWD '.venv\Scripts\python.exe') -Value Invoke-OfflineProbe
        Set-Alias -Name (Join-Path $PWD 'start.ps1') -Value Start-TestServer
        ./start-agentarts.ps1
        ./start-agentarts.ps1 -Port 9876 -Background:$false
        ./start-agentarts.ps1 -CheckOnly
        $global:occupied = $true
        ./start-agentarts.ps1 -WaitForPort
        $global:occupied = $true
        $global:timeoutTest = $true
        try {
            ./start-agentarts.ps1 -WaitForPort
            throw 'Expected an occupied port error'
        } catch {
            if ($_.Exception.Message -notlike 'Port 8764 is still occupied*') { throw }
        }
        Write-Output 'handoff timeout handled'
        """
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copyfile(Path(__file__).resolve().parents[1] / 'start-agentarts.ps1', root / 'start-agentarts.ps1')
            python = root / '.venv' / 'Scripts' / 'python.exe'
            python.parent.mkdir(parents=True)
            python.touch()
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                                    cwd=root, capture_output=True, timeout=25)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors='replace'))
        self.assertIn(b'handoff timeout handled', result.stdout)
        servers = [line for line in result.stdout.splitlines() if line.startswith(b'server=')]
        self.assertEqual(servers, [b'server=8764 background=True', b'server=9876 background=False',
                                   b'server=8764 background=True'])


class AgentArtsPreviewTest(unittest.TestCase):
    def test_preview_build_does_not_replace_current_app_assets_or_database(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / 'data' / 'runtime'
            runtime.mkdir(parents=True)
            with closing(sqlite3.connect(runtime / 'reports.db')) as source, source:
                source.execute('CREATE TABLE sample (name TEXT)')
                source.execute("INSERT INTO sample VALUES ('Original')")
            web = root / 'web'
            web.mkdir()
            for ext, names in [('css', CSS), ('js', JS)]:
                for name in names:
                    (web / f'{name}.{ext}').write_text(f'/* {name} */', encoding='utf-8')
            original_index = '<head>\n  <script defer src="/static/assets/old.js"></script>\n</head>'
            (web / 'index.html').write_text(original_index, encoding='utf-8')
            for name in ('favicon.svg', 'research-landscape.svg', 'statistics-cloud.ply'):
                (web / name).touch()

            target = runtime / 'agentarts-preview-8767'
            prepare(target, root=root)
            self.assertTrue((target / 'web' / 'research-landscape.svg').is_file())
            self.assertEqual((web / 'index.html').read_text(encoding='utf-8'), original_index)
            self.assertRegex((target / 'web' / 'index.html').read_text(encoding='utf-8'), r'/static/assets/app\.[a-f0-9]+\.js')
            self.assertEqual(len(list((target / 'web' / 'assets').glob('app.*'))), 2)
            with closing(sqlite3.connect(target / 'reports.db')) as preview, preview:
                self.assertEqual(preview.execute('SELECT name FROM sample').fetchone(), ('Original',))
                preview.execute("UPDATE sample SET name='Preview only'")
            prepare(target, root=root)
            with closing(sqlite3.connect(target / 'reports.db')) as preview:
                self.assertEqual(preview.execute('SELECT name FROM sample').fetchone(), ('Preview only',))
            with closing(sqlite3.connect(runtime / 'reports.db')) as source:
                self.assertEqual(source.execute('SELECT name FROM sample').fetchone(), ('Original',))
