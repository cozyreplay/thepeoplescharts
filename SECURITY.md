# Security

## What to expect

The app is built for one person on their own computer. It has no user accounts and listens only on `127.0.0.1`. Making it reachable from a network is not supported.

It does protect against web pages you visit trying to reach it: requests must use a local host name, and every change needs a CSRF token.

## Reporting a vulnerability

Please do not open a public issue. Use **Security > Report a vulnerability** on the project's GitHub page, with steps to reproduce.
