import json, sys
KEY = {
 "spring-petclinic": {
   "does-not-guard": ["WebFlowIT.updateOwnerRedirectsAndPersists", "WebFlowIT.formatterParsesPetTypeFromName"],
   "untestable": [],
   "guards": ["OwnerApiIT.updateChangesOwner", "OwnerApiIT.unknownOwnerIsNotFound", "OwnerApiIT.createdOwnerGetsAnId",
              "WebFlowIT.createOwnerWithInvalidTelephoneShowsForm", "WebFlowIT.findByLastNameWithSingleMatchRedirects"],
   "unscored": ["WebFlowIT.unknownOwnerPageIsAnError"],
 },
 "order-service": {
   "does-not-guard": ["BookingApiTest.updateNights", "BookingApiTest.updateStatus"],
   "untestable": ["BookingApiTest.createVipWithLowPoints"],
   "guards": ["BookingApiTest.createWithMismatchedPoints", "BookingApiTest.getWithNonPositiveId",
              "JsonValidationApiTest.signupUnderage"],
   "unscored": [],
 },
}
target, path = sys.argv[1], sys.argv[2]
data = json.load(open(path))
where = {}
for item in data.get("tests", []): where[item["test"]] = item["verdict"]
for item in data.get("disputed", []): where[item["test"]] = "disputed " + ",".join(f"{v['run']}:{v['verdict']}" for v in item["votes"])
for item in data.get("refuted", []): where[item["test"]] = "refuted"
for item in data.get("missing", []): where[item["test"]] = "missing"
ok = True
for want in ("does-not-guard", "untestable", "guards"):
    for test in KEY[target][want]:
        got = where.get(test, "absent")
        flag = "ok  " if got == want else "FAIL"
        ok = ok and got == want
        print(f"{flag} {test}: want {want}, got {got}")
for test in KEY[target]["unscored"]:
    print(f"note {test}: got {where.get(test, 'absent')} (unscored)")
print("summary:", data.get("summary"))
print("other does-not-guard/untestable:", [t["test"] + "=" + t["verdict"] for t in data.get("tests", []) if t["verdict"] in ("does-not-guard", "untestable") and t["test"] not in KEY[target]["does-not-guard"] + KEY[target]["untestable"]])
print("dropped:", [(d["run"], d["test"], d["reason"]) for d in data.get("dropped", [])])
print("PASS" if ok else "NOT PASS")
