package subscriptions

import (
	"net/http/httptest"
	"testing"
)

func TestSensitiveTemplateNamespaceBoundaries(t *testing.T) {
	for _, target := range []string{
		"/assets/SubscriptionsPage-qDjf4QYR.js",
		"/assets/LiveSubscriptionsPage-0hdWz09y.js",
		"/assets/DemoSubscriptionsPage-BkXiQvu8.js",
		"/assets/LiveSubscriptionEditorPage-B9yb0Kut.js",
		"/assets/subscriptions.css",
		"/api/v1/subscriptions",
		"/api/v1/subscriptions/sub_11111111111111111111111111111111",
	} {
		t.Run(target, func(t *testing.T) {
			if template, sensitive := SensitiveTemplate(httptest.NewRequest("GET", target, nil)); sensitive {
				t.Fatalf("ordinary page asset or management read classified as sensitive download: %q", template)
			}
		})
	}
	for _, target := range []string{
		"/subscriptions/v1/config/opaque",
		"/subscriptions/v1/provider/opaque",
		"/subscriptions",
		"/subscriptions?token=opaque",
		"/SUBSCRIPTIONS/v1/config/opaque",
		"//subscriptions/v1/config/opaque",
		"/x/../subscriptions/v1/config/opaque",
		"/x/subscriptions/v1/config/opaque",
		"/%73ubscriptions/v1/config/opaque",
		"/%2573ubscriptions/v1/config/opaque",
		"/%252573ubscriptions/v1/config/opaque",
		"/subscriptions%2fv1%2fconfig%2fopaque",
		"/assets/app.js?next=/subscriptions/v1/config/opaque",
		"/api/v1/subscriptions/sub_11111111111111111111111111111111/download-link",
		"/api/v1/%73ubscriptions/sub_11111111111111111111111111111111/download-link",
	} {
		t.Run(target, func(t *testing.T) {
			if _, sensitive := SensitiveTemplate(httptest.NewRequest("GET", target, nil)); !sensitive {
				t.Fatal("sensitive or malformed subscription namespace escaped classification")
			}
		})
	}
	// A backslash variant must be recognized before ServeMux/path normalization.
	request := httptest.NewRequest("GET", "/assets/app.js", nil)
	request.RequestURI = `/SUBSCRIPTIONS\v1\config\opaque`
	if _, sensitive := SensitiveTemplate(request); !sensitive {
		t.Fatal("backslash namespace escaped classification")
	}
}
