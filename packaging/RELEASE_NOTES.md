First release of **SARRedact**: free, offline PDF redaction for UK Subject Access Requests,
from the makers of SARBlur.

**Download:** `SARRedact-<version>-windows-x64.zip` below. Extract it and run `SARRedact.exe`;
nothing is installed. Windows 10 or 11, 64-bit. The build is not yet code-signed, so Windows may
say "Windows protected your PC": click **More info → Run anyway**.

- Finds names, email addresses, phone numbers, addresses and postcodes, dates of birth, NI and
  NHS numbers, bank and card details, vehicle registrations, IP addresses and ID numbers
- Keep the requester's details with one click: every other place the same data appears is kept too
- Drag over anything missed: text is redacted everywhere it appears
- Exports a flattened PDF (redactions burned in, nothing recoverable) and a redaction log with
  SHA-256 hashes

Scanned pages have no text, so check them by eye and drag boxes over personal data. Always read
the exported PDF before releasing it.

SARRedact is free. If it helps you, you can
[support its development](https://github.com/AVC-Technology-Ltd/SARRedact#support-sarredact).
