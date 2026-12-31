"""Seeker-only citation normalization and fail-closed repair inputs."""
import re
from hashlib import sha256

from review_flow import VERIFIER, citations

CODES={
    "invalid":("address_invalid","Address is outside the local canonical bounds or is invalid."),
    "unresolved":("address_unresolved","Address is ambiguous or unsupported by the normalizer."),
    "missing":("edition_coverage_missing","The approved local edition does not cover the entire address."),
    "unavailable":("edition_unavailable","The local Scripture verifier or edition is unavailable."),
}


class ScriptureFailure(RuntimeError):
    def __init__(self,checks):
        super().__init__("The reply contained an unverified reference.")
        self.checks=checks

    @property
    def repairable(self):
        return all(c["code"] in ("address_invalid","address_unresolved","quotation_mismatch","quotation_inconclusive")
                   for c in self.checks)


def normalize(text):
    text=re.sub(r"([0-9一二三四五六七八九十百]+)\s*章\s*(\d+(?:[–-]\d+)?)\s*[節节]",r"\1:\2",text)
    text=re.sub(r"(?<=\d)[ \t]+([：:–—-])[ \t]*(?=\d)",r"\1",text)
    return re.sub(r"(?<=\d)[ \t]*的(?=大意|意譯|轉述|概述)", " ",text)


def inspect(answer,previous=()):
    refs=citations(VERIFIER,normalize(answer),[])
    failures=[]
    for row in refs:
        status,quotation=row["status"],row["quotation_status"]
        if status!="verified":
            code,reason=CODES.get(status,("edition_unavailable","The result cannot be verified."))
        elif quotation=="mismatch":
            code,reason="quotation_mismatch","Quoted wording does not match the approved edition. Translation difference or paraphrase cannot be inferred from this result."
        elif quotation=="inconclusive":
            code,reason="quotation_inconclusive","The verifier could not uniquely attribute the quoted wording."
        else:
            continue
        failures.append({"reference":row["reference"],"code":code,"reason":reason,
                         "status":status,"quotation_status":quotation,
                         "previously_verified":row["reference"] in previous,
                         "approved_excerpt":[v["text"] for v in row["verses"][:4]]})
    return refs,failures


def summary(answer,refs,failures):
    return {"answer_sha256":sha256(answer.encode()).hexdigest(),
            "references":[{k:r[k] for k in ("reference","status","quotation_status")} for r in refs],
            "failures":[{k:v for k,v in issue.items() if k!="approved_excerpt"} for issue in failures]}
