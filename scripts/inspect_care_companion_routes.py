import sys
sys.path.insert(0, "medivora-ai/backend")
from app.api.v1.care_companion import router
import inspect

print(f"Total Routes Registered: {len(router.routes)}")
for idx, r in enumerate(router.routes, 1):
    methods = ",".join(r.methods)
    path = r.path
    endpoint_func = r.endpoint
    sig = inspect.signature(endpoint_func)
    doc = inspect.getdoc(endpoint_func) or ""
    first_line_doc = doc.split("\n")[0] if doc else "No doc"
    print(f"\n{idx}. [{methods}] /api/v1/care-companion{path}")
    print(f"   Handler: {endpoint_func.__name__}")
    print(f"   Doc: {first_line_doc}")
    # inspect parameters
    for p_name, p_val in sig.parameters.items():
        print(f"     Param: {p_name} ({p_val.annotation}) = {p_val.default}")
