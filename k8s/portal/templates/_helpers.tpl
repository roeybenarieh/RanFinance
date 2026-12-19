{{/* Chart and release naming */}}
{{- define "portal.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "portal.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- define "portal.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Labels. Selector labels are immutable once deployed, so they stay minimal. */}}
{{- define "portal.labels" -}}
helm.sh/chart: {{ include "portal.chart" . }}
app.kubernetes.io/name: {{ include "portal.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* Usage: include "portal.selectorLabels" (dict "root" . "component" "api") */}}
{{- define "portal.selectorLabels" -}}
app.kubernetes.io/name: {{ include "portal.name" .root }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{/* Usage: include "portal.image" (dict "root" . "image" .Values.backend.image) */}}
{{- define "portal.image" -}}
{{- printf "%s:%s" .image.repository (default .root.Chart.AppVersion .image.tag) -}}
{{- end -}}

{{- define "portal.serviceAccountName" -}}
{{- include "portal.fullname" . -}}
{{- end -}}

{{- define "portal.secretName" -}}
{{- required "secrets.existingSecret is required: create a Secret with a DATABASE_URL key (see k8s/README.md)" .Values.secrets.existingSecret -}}
{{- end -}}

{{- define "portal.trustedProxyCidrs" -}}
{{- join "," .Values.network.trustedProxyCidrs -}}
{{- end -}}

{{- define "portal.imagePullSecrets" -}}
{{- with .Values.images.pullSecrets }}
imagePullSecrets:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- end -}}

{{/* Pod and container hardening shared by every workload. */}}
{{- define "portal.podSecurityContext" -}}
runAsNonRoot: true
seccompProfile:
  type: RuntimeDefault
{{- end -}}

{{- define "portal.containerSecurityContext" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: ["ALL"]
{{- end -}}

{{/* Environment shared by the API, worker, migration job, and maintenance job. */}}
{{- define "portal.databaseEnv" -}}
- name: DATABASE_URL
  valueFrom:
    secretKeyRef:
      name: {{ include "portal.secretName" . }}
      key: DATABASE_URL
{{- end -}}

{{- define "portal.originEnv" -}}
- name: PORTAL_ORIGIN
  value: {{ .Values.portal.origin | quote }}
{{- end -}}
