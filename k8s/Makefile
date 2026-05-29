NAMESPACE := pcs-production
DEPLOYMENT := pcs-api
MANIFESTS  := k8s/

.PHONY: deploy rollout-status rollback logs port-forward

deploy:
	kubectl apply -f $(MANIFESTS) -n $(NAMESPACE)

rollout-status:
	kubectl rollout status deployment/$(DEPLOYMENT) -n $(NAMESPACE)

rollback:
	kubectl rollout undo deployment/$(DEPLOYMENT) -n $(NAMESPACE)

logs:
	kubectl logs -f deployment/$(DEPLOYMENT) -n $(NAMESPACE)

port-forward:
	kubectl port-forward svc/$(DEPLOYMENT) 8000:80 -n $(NAMESPACE)
