# Cloud Run notifier IAM handover

The maintained IAM and local-caller procedure is in [Reproducible testing instructions](../../docs/reproducible-testing-instructions.md#5-set-up-the-telegram-service-notifier).

Required boundaries:

- the runtime identity reads only the Telegram and notifier secrets;
- the caller identity can invoke only the notifier service;
- the local caller can impersonate only that caller identity;
- the service rejects unauthenticated Cloud Run requests and invalid HMAC signatures;
- no service-account JSON key, bot token, shared secret, personal account, project ID, or chat ID belongs in Git.
