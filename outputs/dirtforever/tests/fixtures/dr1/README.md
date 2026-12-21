# Real request fixtures

These contain only GameId; no Steam ticket, account ID, cookie, or session token.

- `get-current-version.bin`: 21-byte DR1 LoginService.GetCurrentVersion entity body. GameId is si16(10).
- `get-current-version.chunked.bin`: the same request as the game's raw WinHttpWriteData sequence, including HTTP chunk framing.
- `dr2-version-reference.bin`: 21-byte DR2 Login.GetCurrentVersion entity body from the user's working DirtForever session. GameId is si16(13).

DR1 was captured on 2026-09-15 via the observation-only Frida script, request 1 in `capture-20260915-164802`. Response HTTP status was 404; response Content-Length was 103. The game did not read the response body, so it was not captured.

DR2 reference source: `20260915-180844-1789488524334207300.json`, in the user's installed DirtForever capture directory. This is a capture of a replacement-server session, not an original Codemasters response.

The two entity bodies differ only in the final signed 16-bit GameId value. Both use the same little-endian vdic format. This establishes compatibility for this request, not every RPC schema.
