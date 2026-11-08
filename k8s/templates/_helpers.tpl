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

{{/* Une nouvelle configuration ou un nouveau secret redémarre les pods qui les lisent. */}}
{{- define "simplmarket.empreintes" -}}
checksum/config: {{ include (print .Template.BasePath "/config.yaml") . | sha256sum }}
checksum/secrets: {{ .Values.empreinteSecrets | quote }}
{{- end }}
