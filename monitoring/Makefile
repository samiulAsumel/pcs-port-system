NAMESPACE        := monitoring
CHART            := prometheus-community/kube-prometheus-stack
RELEASE          := kube-prometheus-stack
VALUES           := monitoring/prometheus/values.yaml
ALERT_RULES      := monitoring/prometheus/alerts.yaml
DASHBOARD_JSON   := monitoring/grafana/pcs_dashboard.json
DASHBOARD_CM     := pcs-dashboard

.PHONY: repo-add install upgrade uninstall \
        rules-apply rules-delete \
        dashboard-apply dashboard-delete \
        grafana-password grafana-open \
        prometheus-open status

# ── Helm ──────────────────────────────────────────────────────────────────────
repo-add:
	helm repo add prometheus-community \
	  https://prometheus-community.github.io/helm-charts
	helm repo update

install: repo-add
	helm upgrade --install $(RELEASE) $(CHART) \
	  --namespace $(NAMESPACE) --create-namespace \
	  -f $(VALUES) \
	  --wait --timeout 10m

upgrade:
	helm upgrade $(RELEASE) $(CHART) \
	  --namespace $(NAMESPACE) \
	  -f $(VALUES) \
	  --wait --timeout 10m

uninstall:
	helm uninstall $(RELEASE) --namespace $(NAMESPACE)

# ── Alert rules ───────────────────────────────────────────────────────────────
rules-apply:
	kubectl apply -f $(ALERT_RULES) -n $(NAMESPACE)

rules-delete:
	kubectl delete -f $(ALERT_RULES) -n $(NAMESPACE)

# ── Grafana dashboard ─────────────────────────────────────────────────────────
dashboard-apply:
	kubectl create configmap $(DASHBOARD_CM) \
	  --from-file=pcs_dashboard.json=$(DASHBOARD_JSON) \
	  -n $(NAMESPACE) \
	  --dry-run=client -o yaml | kubectl apply -f -
	# Label so Grafana sidecar picks it up automatically
	kubectl label configmap $(DASHBOARD_CM) \
	  grafana_dashboard=1 \
	  -n $(NAMESPACE) --overwrite

dashboard-delete:
	kubectl delete configmap $(DASHBOARD_CM) -n $(NAMESPACE)

# ── Access ────────────────────────────────────────────────────────────────────
grafana-password:
	@kubectl get secret --namespace $(NAMESPACE) \
	  $(RELEASE)-grafana \
	  -o jsonpath="{.data.admin-password}" | base64 --decode; echo

grafana-open:
	kubectl port-forward -n $(NAMESPACE) \
	  svc/$(RELEASE)-grafana 3000:80

prometheus-open:
	kubectl port-forward -n $(NAMESPACE) \
	  svc/$(RELEASE)-kube-prometheus-prometheus 9090:9090

alertmanager-open:
	kubectl port-forward -n $(NAMESPACE) \
	  svc/$(RELEASE)-kube-prometheus-alertmanager 9093:9093

# ── Status ────────────────────────────────────────────────────────────────────
status:
	@echo "=== Pods ==="
	kubectl get pods -n $(NAMESPACE)
	@echo ""
	@echo "=== PrometheusRules ==="
	kubectl get prometheusrules -n $(NAMESPACE)
	@echo ""
	@echo "=== Helm release ==="
	helm status $(RELEASE) -n $(NAMESPACE)
