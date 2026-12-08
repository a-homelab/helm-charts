{{/*
Expand the name of the chart.
*/}}
{{- define "dragonflydb.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "dragonflydb.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "dragonflydb.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "dragonflydb.labels" -}}
app.kubernetes.io/name: {{ include "dragonflydb.name" . }}
helm.sh/chart: {{ include "dragonflydb.chart" . }}
{{ include "dragonflydb.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- with .Values.labels }}
{{ toYaml . }}
{{- end }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "dragonflydb.selectorLabels" -}}
app.kubernetes.io/instance: {{ .Release.Name }}
{{/*
app.kubernetes.io/name is set authoritatively by the dragonfly operator, so use an alternative selector label
*/}}
benfu.me/dragonflydb-name: {{ include "dragonflydb.name" . }}
{{- end }}

{{/*
Common annotations
*/}}
{{- define "dragonflydb.annotations" -}}
pulley.com/postgres-instance: {{ .Release.Name }}
{{- with .Values.annotations }}
{{ toYaml . }}
{{- end }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "dragonflydb.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "dragonflydb.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
The Secret and key holding the password, for auth.mode password: the
auth.password.existingSecret alias, credentials.existing, or the generated
<fullname>-password. Read back with fromYaml by dragonflydb.yaml and the
generated-credential templates.
*/}}
{{- define "dragonflydb.passwordSecret" -}}
{{- with .Values.auth.password.existingSecret }}
{{- if .name }}
name: {{ .name | quote }}
key: {{ .key | default "password" | quote }}
generated: false
{{- end }}
{{- end }}
{{- if not (dig "name" "" (.Values.auth.password.existingSecret | default dict)) }}
{{- if eq .Values.credentials.mode "existing" }}
name: {{ required "credentials.existing.secretName is required when credentials.mode is existing" .Values.credentials.existing.secretName | quote }}
key: {{ .Values.credentials.existing.secretKey | default "password" | quote }}
generated: false
{{- else if eq .Values.credentials.mode "generated" }}
name: {{ printf "%s-password" (include "dragonflydb.fullname" .) | quote }}
key: "password"
generated: true
{{- else }}
{{- fail (printf "credentials.mode must be generated or existing, not %q" .Values.credentials.mode) }}
{{- end }}
{{- end }}
{{- end }}
