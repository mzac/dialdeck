{{- define "dialdeck.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "dialdeck.fullname" -}}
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

{{- define "dialdeck.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "dialdeck.selectorLabels" -}}
app.kubernetes.io/name: {{ include "dialdeck.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "dialdeck.labels" -}}
helm.sh/chart: {{ include "dialdeck.chart" . }}
{{ include "dialdeck.selectorLabels" . }}
app.kubernetes.io/version: {{ include "dialdeck.versionLabel" . | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/*
Image helpers: ONE place builds the image reference, for the app container and the init container.
  image.digest set      repo:tag@digest, or repo@digest when image.tag is empty
  otherwise             repo:tag (tag defaults to the chart appVersion)
A tag that already carries "@sha256:..." is used as written (older workaround), digest = the part after "@".
*/}}
{{- define "dialdeck.imageDigest" -}}
{{- if .Values.image.digest -}}
{{- .Values.image.digest -}}
{{- else if contains "@" (toString .Values.image.tag) -}}
{{- (split "@" (toString .Values.image.tag))._1 -}}
{{- end -}}
{{- end -}}

{{/* The tag without any digest: image.tag, else the appVersion; empty when pinned by digest alone. */}}
{{- define "dialdeck.imageTag" -}}
{{- if .Values.image.tag -}}
{{- (split "@" (toString .Values.image.tag))._0 -}}
{{- else if not .Values.image.digest -}}
{{- .Chart.AppVersion -}}
{{- end -}}
{{- end -}}

{{- define "dialdeck.image" -}}
{{- $tag := include "dialdeck.imageTag" . -}}
{{- $digest := include "dialdeck.imageDigest" . -}}
{{- if $tag -}}
{{- printf "%s:%s" .Values.image.repository $tag -}}
{{- else -}}
{{- .Values.image.repository -}}
{{- end -}}
{{- if $digest -}}
{{- printf "@%s" $digest -}}
{{- end -}}
{{- end -}}

{{/* image.pullPolicy if set; otherwise Always for the moving latest/edge tags (no digest), else IfNotPresent. */}}
{{- define "dialdeck.imagePullPolicy" -}}
{{- if .Values.image.pullPolicy -}}
{{- .Values.image.pullPolicy -}}
{{- else if and (not (include "dialdeck.imageDigest" .)) (has (include "dialdeck.imageTag" .) (list "latest" "edge")) -}}
Always
{{- else -}}
IfNotPresent
{{- end -}}
{{- end -}}

{{/* app.kubernetes.io/version: the tag without "@digest" (or the appVersion), made a valid label value (<= 63 chars). */}}
{{- define "dialdeck.versionLabel" -}}
{{- $v := include "dialdeck.imageTag" . | default .Chart.AppVersion -}}
{{- $v = regexReplaceAll "[^A-Za-z0-9_.-]" $v "_" | trunc 63 -}}
{{- regexReplaceAll "^[^A-Za-z0-9]+|[^A-Za-z0-9]+$" $v "" -}}
{{- end -}}

{{- define "dialdeck.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{- default (include "dialdeck.fullname" .) .Values.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{- define "dialdeck.secretName" -}}
{{- default (include "dialdeck.fullname" .) .Values.secret.existingSecret -}}
{{- end -}}

{{- define "dialdeck.pvcName" -}}
{{- default (printf "%s-data" (include "dialdeck.fullname" .)) .Values.persistence.existingClaim -}}
{{- end -}}

{{/* Name of the Service that carries RTP (and its external IP) */}}
{{- define "dialdeck.mediaServiceName" -}}
{{- printf "%s-rtp" (include "dialdeck.fullname" .) -}}
{{- end -}}

{{/* Validate values shared by several templates. Included once from the Deployment. */}}
{{- define "dialdeck.validate" -}}
{{- $s := int .Values.rtp.start -}}
{{- $e := int .Values.rtp.end -}}
{{- if or (lt $s 1024) (gt $e 65535) (gt $s $e) -}}
{{- fail (printf "rtp.start/rtp.end must satisfy 1024 <= start <= end <= 65535 (got %d-%d)" $s $e) -}}
{{- end -}}
{{- if not (has .Values.networking.mode (list "hostNetwork" "loadBalancer" "nodePort")) -}}
{{- fail "networking.mode must be hostNetwork, loadBalancer or nodePort" -}}
{{- end -}}
{{- if and .Values.networking.autoDiscoverExternalIP (ne .Values.networking.mode "loadBalancer") -}}
{{- fail "networking.autoDiscoverExternalIP only works with networking.mode=loadBalancer; set externalIP explicitly otherwise" -}}
{{- end -}}
{{- if ne .Values.networking.mode "hostNetwork" -}}
{{- $n := int (add (sub $e $s) 1) -}}
{{- if gt $n (int .Values.networking.maxRtpPorts) -}}
{{- fail (printf "RTP range %d-%d is %d ports; Kubernetes Services list every port, so networking.mode=%s allows at most %d (networking.maxRtpPorts). Shrink rtp.start..rtp.end (about 4 ports per call are needed) or use hostNetwork." $s $e $n .Values.networking.mode (int .Values.networking.maxRtpPorts)) -}}
{{- end -}}
{{- end -}}
{{- if eq .Values.networking.mode "nodePort" -}}
{{- $lo := int .Values.networking.nodePortRange.min -}}
{{- $hi := int .Values.networking.nodePortRange.max -}}
{{- if or (lt $s $lo) (gt $e $hi) -}}
{{- fail (printf "networking.mode=nodePort: the RTP range %d-%d must sit inside the cluster NodePort range %d-%d (the node port must equal the RTP port, because Asterisk advertises its own port). Set rtp.start/rtp.end inside it, e.g. 30000-30099, or change networking.nodePortRange if your API server uses --service-node-port-range." $s $e $lo $hi) -}}
{{- end -}}
{{- end -}}
{{- end -}}
