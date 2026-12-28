# Security

Please report a vulnerability privately, through **Security > Report a vulnerability** on this
repository, not in a public issue.

## How the code treats risk

- Downloaded data is untrusted. Lap files have their race names, driver codes, size and columns
  checked, redirects are refused, and nothing downloaded is executed.
- The race results release is pinned by SHA-256, and packages are pinned by hash.
- The web pages use no packages or cookies. Their one outside request is to the question box's
  server (see `docs/assistant.md`). A Content Security Policy allows only that and the site's
  own files, and text is never inserted as HTML. `site/_headers` repeats the
  policy for hosts that read it.
- GitHub Actions are pinned to commits and run with read-only access unless a job needs more.
- Every push is linted (including security rules), tested, audited for known vulnerable packages
  and scanned by CodeQL.
