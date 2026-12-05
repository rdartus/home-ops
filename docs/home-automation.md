# Home automation (Home Assistant, Zigbee, Thread, Matter)

Namespace `home-automation`, déployé via bjw-s/app-template (aucune chart officielle n'existe pour ces
composants). Zigbee2MQTT et l'OTBR sont épinglés sur **nucsamere** (dongles USB) ; Home Assistant et Matter
Server y ont une préférence non stricte.

| App | Rôle | Exposition | Auth |
| --- | --- | --- | --- |
| `home-assistant` | Core (hostNetwork) | `ha.dartus.fr` | OIDC Authentik (hass-oidc-auth), login local en secours |
| `zigbee2mqtt` | Coordinateur Zigbee (dongle #1) | `z2m.dartus.fr` | ForwardAuth Authentik (`network-authentik-forward-auth`) |
| `mosquitto` | Broker MQTT | ClusterIP 1883 | utilisateurs `z2m` / `homeassistant` (mots de passe Vault) |
| `otbr` | Thread Border Router (dongle #2, hostNetwork) | API REST `192.168.1.20:8081`, sans Ingress | aucune (LAN uniquement) |
| `matter-server` | Contrôleur Matter (hostNetwork) | WS `:5580`, sans Ingress | aucune (LAN uniquement) |

## Secrets (Vault `kv-v2`, alimentés à la reconstruction par `vault-config.yaml`)

| Chemin | Clés | Clés du Secret `vault-cred` (sops) |
| --- | --- | --- |
| `mosquitto/config` | `z2m_password`, `homeassistant_password` | `mosquittoZ2mPassword`, `mosquittoHomeassistantPassword` |
| `zigbee2mqtt/config` | `network_key`, `pan_id`, `ext_pan_id` | `z2mNetworkKey`, `z2mPanId`, `z2mExtPanId` |
| `homeassistant/config` | `client_id`, `client_secret` | `homeassistantOIDCClient`, `homeassistantOIDCSecret` |

Rôles Vault : `rlmosquitto`, `rlzigbee2mqtt`, `rlhomeassistant` (SA `default`, namespace `home-automation`).

Ajouter les clés à `kubernetes/apps/vault/vault/app/vault-secret.sops.yaml` (le fichier reste chiffré) :

```bash
cd kubernetes/apps/vault/vault/app
rand() { openssl rand -base64 36 | tr -dc 'A-Za-z0-9' | head -c 32; }
sops set vault-secret.sops.yaml '["stringData"]["mosquittoZ2mPassword"]' "\"$(rand)\""
sops set vault-secret.sops.yaml '["stringData"]["mosquittoHomeassistantPassword"]' "\"$(rand)\""
# Zigbee : à faire UNE fois, avant le premier démarrage de Z2M (changer ces valeurs = ré-appairer tous les appareils)
sops set vault-secret.sops.yaml '["stringData"]["z2mNetworkKey"]' "\"$(python3 -c 'import secrets,json;print(json.dumps(list(secrets.token_bytes(16))))')\""
sops set vault-secret.sops.yaml '["stringData"]["z2mPanId"]' "\"$(python3 -c 'import secrets;print(secrets.randbelow(0xFFFD)+1)')\""
sops set vault-secret.sops.yaml '["stringData"]["z2mExtPanId"]' "\"$(python3 -c 'import secrets,json;print(json.dumps(list(secrets.token_bytes(8))))')\""
# OIDC : valeurs issues du provider Authentik (voir ci-dessous)
sops set vault-secret.sops.yaml '["stringData"]["homeassistantOIDCClient"]' '"<client id>"'
sops set vault-secret.sops.yaml '["stringData"]["homeassistantOIDCSecret"]' '"<client secret>"'
```

### Cluster déjà en marche

L'`initScript` ne s'exécute qu'à l'initialisation de Vault. Sur le cluster existant, après merge (la ConfigMap
`vault-scripts` est mise à jour avec les `*-policy.json`), depuis le pod Vault (déjà authentifié) :

```bash
for a in mosquitto zigbee2mqtt homeassistant; do
  vault policy write plc$a /config/scripts/$a-policy.json
  vault write auth/kubernetes/role/rl$a bound_service_account_names=default \
    bound_service_account_namespaces=home-automation policies=plc$a audience=vault ttl=24h
done
vault kv put kv-v2/mosquitto/config z2m_password="..." homeassistant_password="..."
vault kv put kv-v2/zigbee2mqtt/config network_key='[...16 octets...]' pan_id=12345 ext_pan_id='[...8 octets...]'
vault kv put kv-v2/homeassistant/config client_id="..." client_secret="..."
```

## Authentik (création manuelle, comme les autres apps)

- **Home Assistant** : provider OAuth2/OpenID, client *confidential*, slug `home-assistant`, redirect URI
  strict `https://ha.dartus.fr/auth/oidc/callback`, scopes `openid profile email`, **une clé de signature**
  sélectionnée (RS256). Les membres du groupe `authentik Admins` deviennent admins HA ; restreindre l'accès via
  les bindings de l'application.
- **Zigbee2MQTT** : provider Proxy en mode *forward auth (single application)* sur `https://z2m.dartus.fr`,
  application rattachée à l'outpost embarqué.

## Matériel / Talos

- 2 dongles sur nucsamere : Zigbee (ex. SONOFF ZBDongle-E / ZBT-2 firmware Zigbee) et Thread (firmware RCP).
  Rallonge USB conseillée (interférences USB3).
- Remplacer les deux `REPLACE_ME` (hostPath `/dev/serial/by-id/...`) dans `zigbee2mqtt` et `otbr` :
  `talosctl -n 192.168.1.20 ls /dev/serial/by-id`. Si le dossier est vide, le pilote USB-série manque dans le
  noyau Talos (system extension à ajouter au schematic).
- `talos/patches/nucsamere.yaml` ajoute les sysctls IPv6 (forwarding + `accept_ra=2`) :
  `talhelper genconfig && talhelper gencommand apply --node nucsamere --extra-flags=--mode=no-reboot | bash`
  (vérifier le nom d'interface `eth0` avec `talosctl get links`).

## Après le déploiement

1. HA : onboarding (compte local propriétaire, conservé en secours), puis intégrations **MQTT**
   (`mosquitto.home-automation.svc.cluster.local:1883`, utilisateur `homeassistant`), **Matter**
   (`ws://matter-server.home-automation.svc.cluster.local:5580/ws`), **OpenThread Border Router**
   (`http://192.168.1.20:8081`). Ces config entries vivent dans `.storage` (PVC sauvegardé par Longhorn).
2. Commissioning Matter depuis l'app mobile HA.
3. Zigbee2MQTT : appairer les appareils depuis `z2m.dartus.fr` (Permit join).
