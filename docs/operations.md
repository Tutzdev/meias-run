# Operations

One process on a VPS shared with other systems. Everything of this shop is named `meiasrun`.

| What | Where |
| --- | --- |
| App | `meiasrun.service`, gunicorn on `127.0.0.1:8085` |
| Code | `/opt/meiasrun/releases/<commit>`, live one at `/opt/meiasrun/current` |
| Photos | `/opt/meiasrun/shared/media` |
| Settings and secrets | `/etc/meiasrun.env` (all names in `.env.example`) |
| Nginx | `/etc/nginx/sites-available/meiasrun` |
| Backups | `/opt/meiasrun/backups` |
| Timers | `meiasrun-orders` (5 min), `meiasrun-clearsessions` and `meiasrun-backup` (daily) |

Commands below run as root on the server.

## First install

On your computer, send the commit to the server:

```bash
git archive --format=tar.gz --output=meiasrun.tar.gz HEAD
scp meiasrun.tar.gz root@<server>:/root/
```

On the server:

```bash
mkdir -p /root/meiasrun-setup && tar -xzf /root/meiasrun.tar.gz -C /root/meiasrun-setup
bash /root/meiasrun-setup/deploy/setup-vps.sh --domain <host> --whatsapp <55 + area code + number>
/opt/meiasrun/bin/release.sh /root/meiasrun.tar.gz
/opt/meiasrun/bin/manage.sh create_owner <username>
```

`setup-vps.sh` can run again at any time. It keeps the secrets and restarts the app. Run it from a fresh copy after changing anything in `deploy/`: a release does not update the server scripts, systemd units or Nginx.

## Publish from GitHub

Set up once:

1. Create a key only for this: `ssh-keygen -t ed25519 -N "" -C meiasrun-deploy -f meiasrun_deploy`.
2. Copy `meiasrun_deploy.pub` to the server and run `setup-vps.sh --repository https://github.com/<owner>/<repo>.git --deploy-key meiasrun_deploy.pub`. The repository must be public. That key can only publish commits that are on `main`.
3. In GitHub, create the environment `production` with the secrets `VPS_HOST`, `VPS_USER` (`meiasrun-deploy`), `VPS_SSH_KEY` (the private key) and `VPS_KNOWN_HOSTS` (the output of `ssh-keyscan -t ed25519 <server>`, compared with `/etc/ssh/ssh_host_ed25519_key.pub`).
4. In the same environment, set **Deployment branches** to `main` only, so a workflow on another branch cannot use the key.
5. Delete the local copy of the private key.

To publish, open **Actions > Deploy > Run workflow** and leave the version empty. It needs a green CI on the latest commit, and creates the release `v1`, `v2` and so on. The one marked **Latest** is live.

A release is built apart, with limited CPU and memory. Then the database is copied and migrated, the live link changes and the app restarts. If the health check fails, the previous release comes back by itself.

## Roll back

Run the same workflow and type the version, for example `v3`. Without GitHub: `/opt/meiasrun/bin/release.sh <commit sha>`.

Migrations are never undone. Add columns in one version and remove the old ones in a later version, so the previous code still works. If the data itself is wrong, restore the copy taken before the release.

## Change the domain

1. Point the DNS `A` record of the domain, and of `www`, to the server. Remove `AAAA` records that point elsewhere.
2. Run `setup-vps.sh --domain newdomain.com.br --redirect-from www.newdomain.com.br`.

The old address starts to redirect and still accepts payment notifications. Then update the webhook address in Mercado Pago and `DEFAULT_FROM_EMAIL` in `/etc/meiasrun.env`.

## Change a setting

```bash
nano /etc/meiasrun.env
systemctl restart meiasrun
curl -I https://<host>/saude/
```

- **Online payment**: follow [payments.md](payments.md).
- **E-mail**: set `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` and `ORDER_NOTIFICATION_EMAIL`. With Gmail the password is an app password. Test with `/opt/meiasrun/bin/manage.sh sendtestemail <address>`.

## Django commands

```bash
/opt/meiasrun/bin/manage.sh changepassword <username>
/opt/meiasrun/bin/manage.sh axes_reset_username <username>
```

The second one unlocks a login blocked by wrong passwords.

## Backup and restore

Every night the database and the photos are copied, and the last 7 of each are kept. Each release also copies the database and keeps the last 3. The copies are on the same disk, so bring one home from time to time:

```bash
scp 'root@<server>:/opt/meiasrun/backups/daily-*' ./backups/
```

Make one now with `systemctl start meiasrun-backup`.

Check that a copy opens, without touching the shop:

```bash
cd /
runuser -u postgres -- createdb meiasrun_check
runuser -u postgres -- pg_restore --exit-on-error --dbname=meiasrun_check < /opt/meiasrun/backups/<file>.dump
runuser -u postgres -- psql meiasrun_check -c "SELECT count(*) FROM orders_order"
runuser -u postgres -- dropdb meiasrun_check
```

Restore for real:

```bash
cd /
systemctl stop meiasrun-orders.timer meiasrun-clearsessions.timer meiasrun
runuser -u postgres -- psql -c "ALTER DATABASE meiasrun RENAME TO meiasrun_old"
runuser -u postgres -- createdb --owner=meiasrun meiasrun
runuser -u postgres -- psql -c "REVOKE ALL ON DATABASE meiasrun FROM PUBLIC"
runuser -u postgres -- pg_restore --exit-on-error --dbname=meiasrun < /opt/meiasrun/backups/<file>.dump
tar -xf /opt/meiasrun/backups/<file>.media.tar -C /opt/meiasrun/shared
systemctl start meiasrun meiasrun-orders.timer meiasrun-clearsessions.timer
```

The data from before the restore stays in `meiasrun_old`. Drop it when the shop is fine. Orders made after the copy are not in it: compare them with the owner's WhatsApp.

## Logs and health

```bash
systemctl status meiasrun
journalctl -u meiasrun -f
journalctl -u meiasrun-orders --since today
systemctl list-timers 'meiasrun-*'
tail -f /var/log/nginx/meiasrun.access.log /var/log/nginx/meiasrun.error.log
```

`/saude/` answers 200 while the app and the database are up. Status 429 means a rate limit in the Nginx file, 502 means the app is down.
