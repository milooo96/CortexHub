# Secrets Management

`SECRETS_BACKEND` controls runtime secret resolution:

- `env` (default): reads secrets from environment variables.
- `aws_ssm`: reads from AWS SSM Parameter Store.
- `vault`: reads from HashiCorp Vault HTTP API.

To resolve secret references, use `secret://<key>` values in `.env`.

Examples:

```env
SECRETS_BACKEND=env
POSTGRES_URL=secret://POSTGRES_URL
OPENAI_API_KEY=secret://OPENAI_API_KEY
```

For Vault, set:

```env
VAULT_ADDR=https://vault.example.com
VAULT_TOKEN=...
```

For AWS SSM, ensure IAM permissions for `ssm:GetParameter` with decrypt.
