# Telegram assistant and Cloud Run notifier

The complete reproducible setup is documented in [Reproducible testing instructions](../../docs/reproducible-testing-instructions.md).

Runtime boundary:

```text
Local analysis or Gemini review
  -> aggregate notification
  -> IAM-authenticated and HMAC-signed HTTPS request
  -> private Cloud Run notifier
  -> Telegram owner message

Telegram owner message
  -> local outbound long-polling assistant
  -> privacy-safe aggregate evidence tools
  -> Gemini answer or confirmed owner action
```

Cloud Run never receives the local database, customer rows, contact details, appointments, or recipient lists. The local Telegram assistant and dashboard must point to the same `SALON_GROWTH_DATA_DIR`.
