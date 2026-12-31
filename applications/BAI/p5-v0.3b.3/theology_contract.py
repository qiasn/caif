"""Canonical fixed-draft Theology Reviewer response contract."""
import json
import re
from jsonschema import Draft202012Validator

VERSION="theology-review/v1"
TEXT={"type":"string","minLength":1,"maxLength":240,"pattern":r"\S"}
NULLABLE={"anyOf":[TEXT,{"type":"null"}]}
SCHEMA={
    "$id":VERSION,"type":"object","additionalProperties":False,
    "required":["decision","reason","references","span","correction"],
    "properties":{
        "decision":{"enum":["PASS","REVISE","STOP"]},
        "reason":TEXT,
        "references":{"type":"array","minItems":1,"maxItems":4,"uniqueItems":True,
                      "items":{"type":"string","minLength":1,"maxLength":80,"pattern":r"\S"}},
        "span":NULLABLE,"correction":NULLABLE,
    },
    "if":{"properties":{"decision":{"const":"PASS"}}},
    "then":{"properties":{"span":{"type":"null"},"correction":{"type":"null"}}},
    "else":{"properties":{"span":TEXT,"correction":TEXT}},
}
VALIDATOR=Draft202012Validator(SCHEMA)


def prompt_contract():
    fields=", ".join(SCHEMA["required"])
    decisions="/".join(SCHEMA["properties"]["decision"]["enum"])
    return (f"Output {VERSION} as one JSON object. Keys: {fields}. "
            f"decision is {decisions}. reason is one short sentence. "
            "references is an array of 1–4 strings copied from allowed_references. "
            "For PASS set span and correction to null. For REVISE or STOP use an exact draft span "
            "and a short correction. Do not copy the instructions or emit an explanation outside JSON.")


class ContractError(ValueError):
    def __init__(self,issues,*,recoverable=True):
        super().__init__("Theology reviewer response failed its contract.")
        self.issues=issues
        self.recoverable=recoverable


def pairs(entries):
    result={}
    for key,value in entries:
        if key in result:
            raise ContractError([{"path":"$","rule":"duplicate_key"}])
        result[key]=value
    return result


def parse(raw,record):
    record["format"]={"markdown_fence":raw.strip().startswith("```"),
                      "thinking_tag":"<think>" in raw or "</think>" in raw}
    fenced=re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*)\r?\n```",raw.strip(),re.S|re.I)
    if fenced:
        raw=fenced[1]
        record["syntax_repair"]="removed_single_outer_markdown_fence"
    try:
        answer=json.loads(raw,object_pairs_hook=pairs)
    except json.JSONDecodeError as exc:
        raise ContractError([{"path":"$","rule":"json_syntax","line":exc.lineno,"column":exc.colno,"parser_message":str(exc)}]) from None
    properties=SCHEMA["properties"]
    record["structure"]={"type":type(answer).__name__}
    if isinstance(answer,dict):
        record["structure"].update({key:type(answer[key]).__name__ for key in properties if key in answer})
        record["unknown_key_count"]=len(answer.keys()-properties.keys())
    errors=[]
    missing=properties.keys()-answer.keys() if isinstance(answer,dict) else ()
    errors.extend({"path":"$."+key,"rule":"required"} for key in sorted(missing))
    errors.extend({"path":"$"+"".join(f"[{part}]" if isinstance(part,int) else "."+part
                    for part in error.absolute_path),"rule":error.validator}
                  for error in VALIDATOR.iter_errors(answer) if error.validator!="required")
    if errors:
        raise ContractError(errors)
    return answer
