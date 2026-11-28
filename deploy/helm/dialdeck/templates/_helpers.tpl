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
app.kubernetes.io/version: {{ .Values.image.tag | default .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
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
