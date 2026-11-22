{{/* Pod Security « restricted » : jamais root, appels système filtrés. Argument : l'utilisateur. */}}
{{- define "simplmarket.pod" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: {{ . }}
  runAsGroup: {{ . }}
  fsGroup: {{ . }}
  seccompProfile: { type: RuntimeDefault }
{{- end }}

{{/* Conteneur sans privilège ni capacité, disque système en lecture seule. */}}
{{- define "simplmarket.conteneur" -}}
securityContext:
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities: { drop: ["ALL"] }
{{- end }}

{{/* Répartit les réplicas sur des nœuds différents quand il y en a plusieurs. Argument : l'application. */}}
{{- define "simplmarket.repartition" -}}
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: kubernetes.io/hostname
    whenUnsatisfiable: ScheduleAnyway
    labelSelector: { matchLabels: { app: {{ . }} } }
{{- end }}

{{/* Une nouvelle configuration redémarre les pods qui la lisent. */}}
{{- define "simplmarket.empreintes" -}}
checksum/config: {{ include (print .Template.BasePath "/config.yaml") . | sha256sum }}
{{- end }}

{{/* Pods de l'api et du worker : identité de l'application (jeton Entra ID injecté par AKS). */}}
{{- define "simplmarket.identite" -}}
serviceAccountName: simplmarket
{{- end }}

{{/* Variables communes à l'api et au worker : configuration, puis secrets recopiés depuis Key Vault. */}}
{{- define "simplmarket.environnement" -}}
envFrom:
  - configMapRef: { name: simplmarket-config }
  - secretRef: { name: simplmarket-secrets }
{{- end }}

{{/* Monter le coffre est ce qui crée et tient à jour le Secret « simplmarket-secrets » (secrets.yaml). */}}
{{- define "simplmarket.volumes" -}}
volumes:
  - { name: tmp, emptyDir: {} }
  - name: coffre
    csi:
      driver: secrets-store.csi.k8s.io
      readOnly: true
      volumeAttributes: { secretProviderClass: simplmarket }
{{- end }}

{{- define "simplmarket.montages" -}}
volumeMounts:
  - { name: tmp, mountPath: /tmp }
  - { name: coffre, mountPath: /mnt/coffre, readOnly: true }
{{- end }}
