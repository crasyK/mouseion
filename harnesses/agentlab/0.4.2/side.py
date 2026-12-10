"""The parts of AgentLab 0.4.2's step that need BrowserGym's libraries (BeautifulSoup with lxml, pyparsing), run in a
side Python that has them at the image's versions (checks/side-python.sh: beautifulsoup4 4.14.2, soupsieve 2.8,
lxml 5.4.0, pyparsing 3.3.3):

    <side python> -I side.py serialize   < {"obs": {...}, "flags": {...}}   -> {"axtree_txt", "pruned_html", "dom_txt"}
    <side python> -I side.py parse       < {"text": "..."}                  -> {"result": {...}} | {"error": "..."}
                                                                               | {"exception": "..."}
    <side python> -I side.py versions                                       -> the libraries' versions

`serialize` is GenericAgent's observation preprocessor (agentlab/agents/dynamic_prompting.py make_obs_preprocessor):
BrowserGym's flatten_dom_to_str, flatten_axtree_to_str and prune_html (browsergym/utils/obs.py, browsergym-core
0.14.3) on the raw observation, with the flags the run's GenericPromptFlags give. `parse` is MainPrompt._parse_answer
for AGENT_4o's flags (think, then action; plan, memory and criticise are hidden): AgentLab's parse_html_tags and
extract_code_blocks (agentlab/llm/llm_utils.py) and the action check HighLevelActionSet.to_python_code does with
BrowserGym's pyparsing action grammar (browsergym/core/action/parsers.py, highlevel.py) for the miniwob_all set.

Copied from AgentLab 0.4.2 and BrowserGym 0.14.3 (Apache License 2.0, Copyright 2024 ServiceNow; the notice in
NOTES.md): the functions below are theirs, unchanged but for the screenshot overlay left out (no screenshot is shown
to the model in this configuration) and the module layout.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

BID_ATTR = "bid"
VIS_ATTR = "browsergym_visibility_ratio"
SOM_ATTR = "browsergym_set_of_marks"
IGNORED_AXTREE_ROLES = ["LineBreak"]
IGNORED_AXTREE_PROPERTIES = ("editable", "readonly", "level", "settable", "multiline", "invalid", "focusable")
# HighLevelActionSet(subsets=["miniwob_all"]).action_set's names: noop (always) and the miniwob_all subset
ACTION_NAMES = ("noop", "mouse_move", "mouse_click", "mouse_dblclick", "mouse_down", "mouse_up", "scroll", "click",
                "keyboard_press", "keyboard_type", "fill")


# ---------------------------------------------------------------- browsergym/utils/obs.py

def flatten_dom_to_str(dom_snapshot, extra_properties=None, with_visible=False, with_clickable=False,
                       with_center_coords=False, with_bounding_box_coords=False, with_som=False,
                       filter_visible_only=False, filter_with_bid_only=False, filter_som_only=False,
                       coord_decimals=0, hide_bid_if_invisible=False, hide_all_bids=False) -> str:
    from bs4 import BeautifulSoup

    def to_string(idx):
        if idx == -1:
            return None
        else:
            return dom_snapshot["strings"][idx]

    def parse_document(document_idx) -> str:
        nodes = dom_snapshot["documents"][document_idx]["nodes"]
        node_children = defaultdict(lambda: [])
        for node_idx in range(len(nodes["nodeName"])):
            parent_idx = nodes["parentIndex"][node_idx]
            if parent_idx != -1:
                node_children[parent_idx].append(node_idx)

        def dfs(node_idx: int, parent_node_skipped: bool) -> str:
            node_type = nodes["nodeType"][node_idx]
            node_name = to_string(nodes["nodeName"][node_idx])
            node_value = to_string(nodes["nodeValue"][node_idx])
            html_before = ""
            html_after = ""
            skip_node = False
            if node_type == 3:
                if not parent_node_skipped and node_value is not None:
                    html_before += node_value
            elif node_type == 4:
                if not parent_node_skipped and node_value is not None:
                    html_before += f"<!CDATA[[{node_value}]]>"
            elif node_type in (7, 8, 9, 10, 11):
                skip_node = True
            else:
                assert node_type == 1
                tag_name = node_name.lower().strip()
                attributes = []
                bid = None
                node_attr_idxs = nodes["attributes"][node_idx]
                for i in range(0, len(node_attr_idxs), 2):
                    attr_name = to_string(node_attr_idxs[i])
                    attr_value = to_string(node_attr_idxs[i + 1])
                    if attr_name == BID_ATTR:
                        bid = attr_value
                    elif attr_name in (VIS_ATTR, SOM_ATTR):
                        pass
                    else:
                        if attr_value is None:
                            attributes.append(f"{attr_name}")
                        else:
                            attributes.append(f'{attr_name}="{attr_value}"')
                skip_node, extra_attributes_to_print = _process_bid(
                    bid, extra_properties=extra_properties, with_visible=with_visible,
                    with_clickable=with_clickable, with_center_coords=with_center_coords,
                    with_bounding_box_coords=with_bounding_box_coords, with_som=with_som,
                    filter_visible_only=filter_visible_only, filter_with_bid_only=filter_with_bid_only,
                    filter_som_only=filter_som_only, coord_decimals=coord_decimals)
                attributes = extra_attributes_to_print + attributes
                if not (hide_all_bids or bid is None or (
                        hide_bid_if_invisible and extra_properties.get(bid, {}).get("visibility", 0) < 0.5)):
                    attributes.insert(0, f'bid="{bid}"')
                if not skip_node:
                    html_before += f"<{tag_name}" + " ".join([""] + attributes) + ">"
                    html_after += f"</{tag_name}>"
            html = ""
            html += html_before
            if node_idx in nodes["contentDocumentIndex"]["index"]:
                sub_document_idx = nodes["contentDocumentIndex"]["value"][
                    nodes["contentDocumentIndex"]["index"].index(node_idx)]
                html += parse_document(document_idx=sub_document_idx)
            for child_idx in node_children[node_idx]:
                html += dfs(node_idx=child_idx, parent_node_skipped=skip_node)
            html += html_after
            return html

        html = dfs(node_idx=0, parent_node_skipped=False)
        soup = BeautifulSoup(html, "lxml")
        html = soup.prettify()
        return html

    html = parse_document(document_idx=0)
    return html


def _get_coord_str(coord, decimals):
    if isinstance(coord, str):
        coord = list(map(float, ast.literal_eval(coord)))
    coord_format = f".{decimals}f"
    coord_str = ",".join([f"{c:{coord_format}}" for c in coord])
    return f"({coord_str})"


def _process_bid(bid, extra_properties=None, with_visible=False, with_clickable=False, with_center_coords=False,
                 with_bounding_box_coords=False, with_som=False, filter_visible_only=False,
                 filter_with_bid_only=False, filter_som_only=False, coord_decimals=0):
    if extra_properties is None:
        if any((with_visible, with_clickable, with_center_coords, with_bounding_box_coords, with_som,
                filter_visible_only, filter_with_bid_only, filter_som_only)):
            raise ValueError("extra_properties argument required")
        else:
            extra_properties = {}
    skip_element = False
    attributes_to_print = []
    if bid is None:
        if filter_with_bid_only:
            skip_element = True
        if filter_som_only:
            skip_element = True
        if filter_visible_only:
            pass
    else:
        if bid in extra_properties:
            node_vis = extra_properties[bid]["visibility"]
            node_bbox = extra_properties[bid]["bbox"]
            node_is_clickable = extra_properties[bid]["clickable"]
            node_in_som = extra_properties[bid]["set_of_marks"]
            node_is_visible = node_vis >= 0.5
            if filter_visible_only and not node_is_visible:
                skip_element = True
            if filter_som_only and not node_in_som:
                skip_element = True
            if with_som and node_in_som:
                attributes_to_print.insert(0, "som")
            if with_visible and node_is_visible:
                attributes_to_print.insert(0, "visible")
            if with_clickable and node_is_clickable:
                attributes_to_print.insert(0, "clickable")
            if with_center_coords and node_bbox is not None:
                x, y, width, height = node_bbox
                center = (x + width / 2, y + height / 2)
                attributes_to_print.insert(0, f'center="{_get_coord_str(center, coord_decimals)}"')
            if with_bounding_box_coords and node_bbox is not None:
                x, y, width, height = node_bbox
                box = (x, y, x + width, y + height)
                attributes_to_print.insert(0, f'box="{_get_coord_str(box, coord_decimals)}"')
    return skip_element, attributes_to_print


def flatten_axtree_to_str(AX_tree, extra_properties=None, with_visible=False, with_clickable=False,
                          with_center_coords=False, with_bounding_box_coords=False, with_som=False,
                          skip_generic=True, filter_visible_only=False, filter_with_bid_only=False,
                          filter_som_only=False, coord_decimals=0, ignored_roles=IGNORED_AXTREE_ROLES,
                          ignored_properties=IGNORED_AXTREE_PROPERTIES, remove_redundant_static_text=True,
                          hide_bid_if_invisible=False, hide_all_children=False, hide_all_bids=False) -> str:
    node_id_to_idx = {}
    for idx, node in enumerate(AX_tree["nodes"]):
        node_id_to_idx[node["nodeId"]] = idx

    def dfs(node_idx: int, depth: int, parent_node_filtered: bool, parent_node_name: str) -> str:
        tree_str = ""
        node = AX_tree["nodes"][node_idx]
        indent = "\t" * depth
        skip_node = False
        filter_node = False
        node_role = node["role"]["value"]
        node_name = ""
        if node_role in ignored_roles:
            skip_node = True
        elif "name" not in node:
            skip_node = True
        else:
            node_name = node["name"]["value"]
            if "value" in node and "value" in node["value"]:
                node_value = node["value"]["value"]
            else:
                node_value = None
            bid = node.get("browsergym_id", None)
            attributes = []
            for property in node.get("properties", []):
                if "value" not in property:
                    continue
                if "value" not in property["value"]:
                    continue
                prop_name = property["name"]
                prop_value = property["value"]["value"]
                if prop_name in ignored_properties:
                    continue
                elif prop_name in ("required", "focused", "atomic"):
                    if prop_value:
                        attributes.append(prop_name)
                else:
                    attributes.append(f"{prop_name}={repr(prop_value)}")
            if skip_generic and node_role == "generic" and not attributes:
                skip_node = True
            if hide_all_children and parent_node_filtered:
                skip_node = True
            if node_role == "StaticText":
                if parent_node_filtered:
                    skip_node = True
                elif remove_redundant_static_text and node_name in parent_node_name:
                    skip_node = True
            else:
                filter_node, extra_attributes_to_print = _process_bid(
                    bid, extra_properties=extra_properties, with_visible=with_visible,
                    with_clickable=with_clickable, with_center_coords=with_center_coords,
                    with_bounding_box_coords=with_bounding_box_coords, with_som=with_som,
                    filter_visible_only=filter_visible_only, filter_with_bid_only=filter_with_bid_only,
                    filter_som_only=filter_som_only, coord_decimals=coord_decimals)
                skip_node = skip_node or filter_node
                attributes = extra_attributes_to_print + attributes
            if not skip_node:
                if node_role == "generic" and not node_name:
                    node_str = f"{node_role}"
                else:
                    node_str = f"{node_role} {repr(node_name.strip())}"
                if not (hide_all_bids or bid is None or (
                        hide_bid_if_invisible and extra_properties.get(bid, {}).get("visibility", 0) < 0.5)):
                    node_str = f"[{bid}] " + node_str
                if node_value is not None:
                    node_str += f' value={repr(node["value"]["value"])}'
                if attributes:
                    node_str += ", ".join([""] + attributes)
                tree_str += f"{indent}{node_str}"
        for child_node_id in node["childIds"]:
            if child_node_id not in node_id_to_idx or child_node_id == node["nodeId"]:
                continue
            child_depth = depth if skip_node else (depth + 1)
            child_str = dfs(node_id_to_idx[child_node_id], child_depth, parent_node_filtered=filter_node,
                            parent_node_name=node_name)
            if child_str:
                if tree_str:
                    tree_str += "\n"
                tree_str += child_str
        return tree_str

    tree_str = dfs(0, 0, False, "")
    return tree_str


def prune_html(html):
    from bs4 import BeautifulSoup

    html = re.sub(r"\n", " ", html)
    html = re.sub(r"<!--(.*?)-->", "", html, flags=re.MULTILINE)
    soup = BeautifulSoup(html, "lxml")
    for tag in reversed(soup.find_all()):
        if tag.name in ("html", "body"):
            tag.unwrap()
        elif tag.name in ("style", "link", "script", "br"):
            tag.decompose()
        elif tag.name in ("div", "span", "i", "p") and len(tag.attrs) == 1 and tag.has_attr("bid"):
            if not tag.contents:
                tag.decompose()
            else:
                tag.unwrap()
    html = soup.prettify()
    return html


def serialize(obs: dict[str, Any], flags: dict[str, Any]) -> dict[str, str]:
    """make_obs_preprocessor(flags.obs)'s texts (the screenshot overlay left out)."""
    kw = dict(extra_properties=obs["extra_element_properties"], with_visible=flags["extract_visible_tag"],
              with_clickable=flags["extract_clickable_tag"], with_center_coords=flags["extract_coords"] == "center",
              with_bounding_box_coords=flags["extract_coords"] == "box",
              filter_visible_only=flags["filter_visible_elements_only"],
              filter_with_bid_only=flags["filter_with_bid_only"], filter_som_only=flags["filter_som_only"])
    dom_txt = flatten_dom_to_str(obs["dom_object"], **kw)
    axtree_txt = flatten_axtree_to_str(obs["axtree_object"], **kw)
    return {"axtree_txt": axtree_txt, "pruned_html": prune_html(dom_txt), "dom_txt": dom_txt}


# ---------------------------------------------------------------- browsergym/core/action/parsers.py

@dataclass
class NamedArgument:
    name: str
    value: Any

    def __repr__(self):
        return f"{self.name}={repr(self.value)}"


_PARSER = None


def _build_highlevel_action_parser():
    import pyparsing as pp

    def make_keyword(kwd_str, kwd_value):
        return pp.Keyword(kwd_str).set_parse_action(pp.replace_with(kwd_value))

    TRUE = make_keyword("True", True)
    FALSE = make_keyword("False", False)
    NONE = make_keyword("None", None)
    LBRACK, RBRACK, LBRACE, RBRACE, LPAREN, RPAREN, COLON = map(pp.Suppress, "[]{}():")

    def literal_eval(toks):
        return ast.literal_eval(toks[0])

    string = pp.python_quoted_string().set_parse_action(literal_eval)
    number = pp.pyparsing_common.number()
    dict_ = pp.Forward().set_name("dict")
    list_ = pp.Forward().set_name("list")
    _tuple = pp.Forward().set_name("tuple")
    element = (string | number | dict_ | list_ | _tuple | TRUE | FALSE | NONE).set_name("element")
    list_items = pp.DelimitedList(element, allow_trailing_delim=True).set_name(None)
    list_ << pp.Group(LBRACK + pp.Optional(list_items) + RBRACK, aslist=True)
    _tuple << pp.Group(LPAREN + pp.Optional(list_items) + RPAREN, aslist=True).set_parse_action(
        lambda tokens: tuple(tokens[0]))
    dict_item = pp.Group(string + COLON + element, aslist=True).set_name("dict item")
    dict_items = pp.DelimitedList(dict_item, allow_trailing_delim=True).set_name(None)
    dict_ << pp.Dict(LBRACE + pp.Optional(dict_items) + RBRACE, asdict=True)
    arg = element
    list_args = pp.DelimitedList(arg, allow_trailing_delim=True).set_name(None)
    named_arg = (pp.pyparsing_common.identifier() + pp.Literal("=") + element).set_parse_action(
        lambda tokens: NamedArgument(name=tokens[0], value=tokens[2]))
    list_named_args = pp.DelimitedList(named_arg, allow_trailing_delim=True).set_name(None)
    function_call = pp.pyparsing_common.identifier() + pp.Group(
        LPAREN + pp.Optional(list_args) + pp.Optional(list_named_args) + RPAREN, aslist=True)
    multiple_function_calls = pp.DelimitedList(pp.Group(function_call), delim="")
    multiple_function_calls.ignore(pp.python_style_comment())
    return multiple_function_calls


def to_python_code_check(action: str, multiaction: bool = False, strict: bool = False) -> None:
    """HighLevelActionSet.to_python_code up to its checks (the code it builds is the environment's)."""
    global _PARSER
    if _PARSER is None:
        _PARSER = _build_highlevel_action_parser()
    if strict:
        function_calls = _PARSER.parse_string(action, parse_all=True)
        function_calls = function_calls.as_list()
    else:
        function_calls = _PARSER.search_string(action)
        function_calls = sum(function_calls.as_list(), [])
    if not function_calls:
        raise ValueError("Received an empty action.")
    elif len(function_calls) > 1 and not multiaction:
        raise ValueError("Received a multi-action, only single-actions are allowed.")
    for function_name, function_args in function_calls:
        if function_name not in ACTION_NAMES:
            raise NameError(f"Invalid action type '{function_name}'.")
        ", ".join([repr(arg) for arg in function_args])


# ---------------------------------------------------------------- agentlab/llm/llm_utils.py, dynamic_prompting.py

class ParseError(Exception):
    pass


def extract_html_tags(text, keys):
    content_dict = {}
    for key in keys:
        pattern = f"<{key}>(.*?)</{key}>"
        matches = re.findall(pattern, text, re.DOTALL)
        if matches:
            content_dict[key] = [match.strip() for match in matches]
    return content_dict


def extract_code_blocks(text) -> list[tuple[str, str]]:
    pattern = re.compile(r"```(\w*\n)?(.*?)```", re.DOTALL)
    matches = pattern.findall(text)
    return [(match[0].strip(), match[1].strip()) for match in matches]


def parse_html_tags(text, keys=(), optional_keys=(), merge_multiple=False):
    all_keys = tuple(keys) + tuple(optional_keys)
    content_dict = extract_html_tags(text, all_keys)
    retry_messages = []
    for key in all_keys:
        if key not in content_dict:
            if key not in optional_keys:
                retry_messages.append(f"Missing the key <{key}> in the answer.")
        else:
            val = content_dict[key]
            content_dict[key] = val[0]
            if len(val) > 1:
                if not merge_multiple:
                    retry_messages.append(
                        f"Found multiple instances of the key {key}. You should have only one of them.")
                else:
                    content_dict[key] = "\n".join(val)
    valid = len(retry_messages) == 0
    retry_message = "\n".join(retry_messages)
    return content_dict, valid, retry_message


def parse_html_tags_raise(text, keys=(), optional_keys=(), merge_multiple=False):
    content_dict, valid, retry_message = parse_html_tags(text, keys, optional_keys, merge_multiple=merge_multiple)
    if not valid:
        raise ParseError(retry_message)
    return content_dict


def parse_answer(text_answer: str, is_strict: bool | None = None) -> dict[str, Any]:
    """MainPrompt._parse_answer with think visible and plan, memory, criticise hidden: Think._parse_answer, then
    ActionPrompt._parse_answer."""
    ans_dict: dict[str, Any] = {}
    try:
        ans_dict.update(parse_html_tags_raise(text_answer, keys=["think"], merge_multiple=True))
    except ParseError as e:
        ans_dict.update({"think": text_answer, "parse_error": str(e)})
    try:
        a = parse_html_tags_raise(text_answer, keys=["action"], merge_multiple=True)
    except ParseError as e:
        if is_strict:
            raise e
        blocks = extract_code_blocks(text_answer)
        if len(blocks) == 0:
            raise e
        code = "\n".join([block for _, block in blocks])
        a = {"action": code, "parse_error": str(e)}
    try:
        if a["action"] == "None":
            a["action"] = None
        else:
            to_python_code_check(a["action"])
    except Exception as e:
        raise ParseError(f"Error while parsing action\n: {e}\n"
                         "Make sure your answer is restricted to the allowed actions.")
    ans_dict.update(a)
    return ans_dict


def parse(text: Any) -> dict[str, Any]:
    try:
        return {"result": parse_answer(text)}
    except ParseError as e:
        return {"error": str(e)}
    except Exception as e:  # noqa: BLE001  (a null content: AgentLab's process meets the same)
        return {"exception": f"{type(e).__name__}: {e}"}


def versions() -> dict[str, str]:
    import importlib.metadata as md
    return {p: md.version(p) for p in ("beautifulsoup4", "soupsieve", "lxml", "pyparsing")}


def main(argv: list[str]) -> int:
    op = argv[0] if argv else ""
    if op == "versions":
        out: Any = versions()
    elif op == "serialize":
        d = json.loads(sys.stdin.read())
        out = serialize(d["obs"], d["flags"])
    elif op == "parse":
        out = parse(json.loads(sys.stdin.read())["text"])
    elif op == "batch":   # one process for many calls: a list of {"op", ...}
        out = []
        for d in json.loads(sys.stdin.read()):
            out.append(serialize(d["obs"], d["flags"]) if d["op"] == "serialize" else parse(d["text"]))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
