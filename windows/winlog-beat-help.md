# Windows Deployment Guidance

## Bulk rollout tips
- Use a Group Policy Startup Script to call `Install-Filebeat.ps1` with the appropriate `-LogstashHost` and `-SiteName` parameters.
- For environments without GPO, leverage PowerShell Remoting: `Invoke-Command -ComputerName <servers> -FilePath \\share\\Install-Filebeat.ps1 -ArgumentList '-LogstashHost','10.0.0.4','-SiteName','intranet'`.
- Ensure outbound TCP 5044/5045 is allowed to the Ubuntu collector. No other egress is required.

## Troubleshooting
- Check `C:\Program Files\Filebeat\logs\filebeat` for connection or parsing errors.
- Run `"C:\Program Files\Filebeat\filebeat.exe" test output` to verify Logstash connectivity.
- Validate IIS log permissions: the `Local System` account must read `C:\inetpub\logs`.
- If TLS is enabled, copy the Logstash certificate to `C:\Program Files\Filebeat\certs` and uncomment the TLS section in `filebeat.yml`.

## Updating configuration
- Edit `C:\Program Files\Filebeat\filebeat.yml` and restart the service: `Restart-Service filebeat`.
- For mass changes, re-run `Install-Filebeat.ps1` with `-Force` (future improvement) or distribute updated templates and restart.
