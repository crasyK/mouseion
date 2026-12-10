"""STORM 1.1.1's own text and data code that decides what later requests say, ported as it is
(knowledge_storm/utils.py ArticleTextProcessing; interface.py Information, ArticleSectionNode, Article;
storm_wiki/modules/storm_dataclass.py DialogueTurn, StormInformationTable, StormArticle). Where STORM's outcome
depends on Python's string hash (`list(set(...))` of strings: the order of a URL's snippets, of a retrieval's
snippets) or on thread timing, the caller passes the order the world log shows (gap 6); everything else is STORM's
code line for line. The MiniLM encoder and numpy's ranking are the world's (`rank` entries).

Ported from STORM (knowledge-storm 1.1.1, MIT License, Copyright (c) 2024 Stanford Open Virtual Assistant Lab).
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------- utils.ArticleTextProcessing

def limit_word_count_preserve_newline(input_string: str, max_word_count: int) -> str:
    word_count = 0
    limited_string = ""
    for word in input_string.split("\n"):
        line_words = word.split()
        for lw in line_words:
            if word_count < max_word_count:
                limited_string += lw + " "
                word_count += 1
            else:
                break
        if word_count >= max_word_count:
            break
        limited_string = limited_string.strip() + "\n"
    return limited_string.strip()


def remove_citations(s: str) -> str:
    return re.sub(r"\[\d+(?:,\s*\d+)*\]", "", s)


def parse_citation_indices(s: str) -> List[int]:
    matches = re.findall(r"\[\d+\]", s)
    return [int(index[1:-1]) for index in matches]


def remove_uncompleted_sentences_with_citations(text: str) -> str:
    def replace_with_individual_brackets(match):
        numbers = match.group(1).split(", ")
        return " ".join(f"[{n}]" for n in numbers)

    def deduplicate_group(match):
        citations = match.group(0)
        # list(set(...)) then sorted by number: the order is the sort's (equal numbers are equal strings)
        unique_citations = list(set(re.findall(r"\[\d+\]", citations)))
        sorted_citations = sorted(unique_citations, key=lambda x: int(x.strip("[]")))
        return "".join(sorted_citations)

    text = re.sub(r"\[([0-9, ]+)\]", replace_with_individual_brackets, text)
    text = re.sub(r"(\[\d+\])+", deduplicate_group, text)
    eos_pattern = r"([.!?])\s*(\[\d+\])?\s*"
    matches = list(re.finditer(eos_pattern, text))
    if matches:
        last_match = matches[-1]
        text = text[: last_match.end()].strip()
    return text


def clean_up_citation(dlg_history: List["DialogueTurn"]) -> List["DialogueTurn"]:
    for turn in dlg_history:
        if "References:" in turn.agent_utterance:
            turn.agent_utterance = turn.agent_utterance[: turn.agent_utterance.find("References:")]
        if "Sources:" in turn.agent_utterance:
            turn.agent_utterance = turn.agent_utterance[: turn.agent_utterance.find("Sources:")]
        turn.agent_utterance = turn.agent_utterance.replace("Answer:", "").strip()
        try:
            max_ref_num = max([int(x) for x in re.findall(r"\[(\d+)\]", turn.agent_utterance)])
        except Exception:  # noqa: BLE001
            max_ref_num = 0
        if max_ref_num > len(turn.search_results):
            for i in range(len(turn.search_results), max_ref_num + 1):
                turn.agent_utterance = turn.agent_utterance.replace(f"[{i}]", "")
        turn.agent_utterance = remove_uncompleted_sentences_with_citations(turn.agent_utterance)
    return dlg_history


def clean_up_outline(outline: str, topic: str = "") -> str:
    output_lines = []
    current_level = 0
    for line in outline.split("\n"):
        stripped_line = line.strip()
        if topic != "" and f"# {topic.lower()}" in stripped_line.lower():
            output_lines = []
        if stripped_line.startswith("#"):
            current_level = stripped_line.count("#")
            output_lines.append(stripped_line)
        elif stripped_line.startswith("-"):
            subsection_header = "#" * (current_level + 1) + " " + stripped_line[1:].strip()
            output_lines.append(subsection_header)
    outline = "\n".join(output_lines)
    outline = re.sub(r"#[#]? See also.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? See Also.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? Notes.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? References.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? External links.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? External Links.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? Bibliography.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? Further reading*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? Further Reading*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? Summary.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? Appendices.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"#[#]? Appendix.*?(?=##|$)", "", outline, flags=re.DOTALL)
    outline = re.sub(r"\[.*?\]", "", outline)
    return outline


def clean_up_section(text: str) -> str:
    paragraphs = text.split("\n")
    output_paragraphs = []
    summary_sec_flag = False
    for p in paragraphs:
        p = p.strip()
        if len(p) == 0:
            continue
        if not p.startswith("#"):
            p = remove_uncompleted_sentences_with_citations(p)
        if summary_sec_flag:
            if p.startswith("#"):
                summary_sec_flag = False
            else:
                continue
        if p.startswith("Overall") or p.startswith("In summary") or p.startswith("In conclusion"):
            continue
        if "# Summary" in p or "# Conclusion" in p:
            summary_sec_flag = True
            continue
        output_paragraphs.append(p)
    return "\n\n".join(output_paragraphs)


def update_citation_index(s: str, citation_map: Dict[int, int]) -> str:
    for original_citation in citation_map:
        s = s.replace(f"[{original_citation}]", f"__PLACEHOLDER_{original_citation}__")
    for original_citation, unify_citation in citation_map.items():
        s = s.replace(f"__PLACEHOLDER_{original_citation}__", f"[{unify_citation}]")
    return s


def parse_article_into_dict(input_string: str) -> Dict[str, Dict]:
    lines = input_string.split("\n")
    lines = [line for line in lines if line.strip()]
    root: Dict[str, Any] = {"content": "", "subsections": {}}
    current_path = [(root, -1)]
    for line in lines:
        if line.startswith("#"):
            level = line.count("#")
            title = line.strip("# ").strip()
            new_section = {"content": "", "subsections": {}}
            while current_path and current_path[-1][1] >= level:
                current_path.pop()
            current_path[-1][0]["subsections"][title] = new_section
            current_path.append((new_section, level))
        else:
            current_path[-1][0]["content"] += line + "\n"
    return root["subsections"]


# ---------------------------------------------------------------- interface.py

class Information:
    def __init__(self, url, description, snippets, title, meta=None):
        self.description = description
        self.snippets = snippets
        self.title = title
        self.url = url
        self.meta = meta if meta is not None else {}
        self.citation_uuid = -1

    @classmethod
    def from_dict(cls, info_dict):
        info = cls(url=info_dict["url"], description=info_dict["description"], snippets=info_dict["snippets"],
                   title=info_dict["title"], meta=info_dict.get("meta", None))
        info.citation_uuid = int(info_dict.get("citation_uuid", -1))
        return info


class ArticleSectionNode:
    def __init__(self, section_name: str, content=None):
        self.section_name = section_name
        self.content = content
        self.children: List[ArticleSectionNode] = []

    def add_child(self, new_child_node, insert_to_front=False):
        if insert_to_front:
            self.children.insert(0, new_child_node)
        else:
            self.children.append(new_child_node)

    def remove_child(self, child):
        self.children.remove(child)


# ---------------------------------------------------------------- storm_dataclass.py

class DialogueTurn:
    def __init__(self, agent_utterance: str = None, user_utterance: str = None,
                 search_queries: Optional[List[str]] = None, search_results: Optional[List[Information]] = None):
        self.agent_utterance = agent_utterance
        self.user_utterance = user_utterance
        self.search_queries = search_queries
        self.search_results = search_results


class StormInformationTable:
    """The table of collected information. `snippet_order` (url → snippets, the world log's `conversations`
    entry) stands for `list(set(url_to_info[url].snippets))`: the copy checks it holds the same snippets."""

    def __init__(self, conversations, snippet_order: Dict[str, List[str]]):
        self.conversations = conversations
        self.url_to_info: Dict[str, Information] = {}
        for persona, conv in conversations:
            for turn in conv:
                for storm_info in turn.search_results:
                    if storm_info.url in self.url_to_info:
                        self.url_to_info[storm_info.url].snippets.extend(storm_info.snippets)
                    else:
                        self.url_to_info[storm_info.url] = storm_info
        for url in self.url_to_info:
            have = self.url_to_info[url].snippets
            logged = snippet_order.get(url)
            if logged is None or set(logged) != set(have) or len(logged) != len(set(have)):
                raise OrderMismatch(f"the snippets of {url!r} differ from the world log's")
            self.url_to_info[url].snippets = list(logged)
        self.collected_urls: List[str] = []
        self.collected_snippets: List[str] = []

    def prepare_table_for_retrieval(self):
        """Without the encoder (the world's): the lists its indices refer to."""
        self.collected_urls = []
        self.collected_snippets = []
        for url, information in self.url_to_info.items():
            for snippet in information.snippets:
                self.collected_urls.append(url)
                self.collected_snippets.append(snippet)

    def retrieve_information(self, top: List[List[int]], out_order: List[List[Any]]) -> List[Information]:
        """retrieve_information after the encoder and argsort: `top` the indices argsort put last, per query, best
        first (the world log's `rank`); `out_order` the snippet sets' order STORM's set iteration gave."""
        selected_urls = []
        selected_snippets = []
        for idxs in top:
            for i in idxs:
                selected_urls.append(self.collected_urls[i])
                selected_snippets.append(self.collected_snippets[i])
        url_to_snippets: Dict[str, set] = {}
        for url, snippet in zip(selected_urls, selected_snippets):
            if url not in url_to_snippets:
                url_to_snippets[url] = set()
            url_to_snippets[url].add(snippet)
        if [u for u, _ in out_order] != list(url_to_snippets):
            raise OrderMismatch("the retrieved URLs differ from the world log's")
        selected_url_to_info = {}
        for (url, logged) in out_order:
            if set(logged) != url_to_snippets[url] or len(logged) != len(url_to_snippets[url]):
                raise OrderMismatch(f"the retrieved snippets of {url!r} differ from the world log's")
            selected_url_to_info[url] = copy.deepcopy(self.url_to_info[url])
            selected_url_to_info[url].snippets = list(logged)
        return list(selected_url_to_info.values())


class OrderMismatch(Exception):
    """The copy's STORM state and the world log's order entries disagree."""


class StormArticle:
    def __init__(self, topic_name):
        self.root = ArticleSectionNode(topic_name)
        self.reference: Dict[str, Any] = {"url_to_unified_index": {}, "url_to_info": {}}

    def find_section(self, node: ArticleSectionNode, name: str) -> Optional[ArticleSectionNode]:
        if node.section_name == name:
            return node
        for child in node.children:
            result = self.find_section(child, name)
            if result:
                return result
        return None

    def _merge_new_info_to_references(self, new_info_list: List[Information], index_to_keep=None) -> Dict[int, int]:
        citation_idx_mapping = {}
        for idx, storm_info in enumerate(new_info_list):
            if index_to_keep is not None and idx not in index_to_keep:
                continue
            url = storm_info.url
            if url not in self.reference["url_to_unified_index"]:
                self.reference["url_to_unified_index"][url] = len(self.reference["url_to_unified_index"]) + 1
                self.reference["url_to_info"][url] = storm_info
            else:
                existing_snippets = self.reference["url_to_info"][url].snippets
                existing_snippets.extend(storm_info.snippets)
                # list(set(...)): the order reaches no request (only url_to_info.json)
                self.reference["url_to_info"][url].snippets = list(set(existing_snippets))
            citation_idx_mapping[idx + 1] = self.reference["url_to_unified_index"][url]
        return citation_idx_mapping

    def insert_or_create_section(self, article_dict: Dict[str, Dict], parent_section_name: str = None,
                                 trim_children=False):
        parent_node = self.root if parent_section_name is None else self.find_section(self.root, parent_section_name)
        if trim_children:
            section_names = set(article_dict.keys())
            for child in parent_node.children[:]:
                if child.section_name not in section_names:
                    parent_node.remove_child(child)
        for section_name, content_dict in article_dict.items():
            current_section_node = self.find_section(parent_node, section_name)
            if current_section_node is None:
                current_section_node = ArticleSectionNode(section_name=section_name,
                                                          content=content_dict["content"].strip())
                insert_to_front = (parent_node.section_name == self.root.section_name
                                   and current_section_node.section_name == "summary")
                parent_node.add_child(current_section_node, insert_to_front=insert_to_front)
            else:
                current_section_node.content = content_dict["content"].strip()
            self.insert_or_create_section(article_dict=content_dict["subsections"], parent_section_name=section_name,
                                          trim_children=True)

    def update_section(self, current_section_content: str, current_section_info_list: List[Information],
                       parent_section_name: Optional[str] = None):
        if current_section_info_list is not None:
            references = set([int(x) for x in re.findall(r"\[(\d+)\]", current_section_content)])
            if len(references) > 0:
                max_ref_num = max(references)
                if max_ref_num > len(current_section_info_list):
                    for i in range(len(current_section_info_list), max_ref_num + 1):
                        current_section_content = current_section_content.replace(f"[{i}]", "")
                        if i in references:
                            references.remove(i)
            index_to_keep = [i - 1 for i in references]
            citation_mapping = self._merge_new_info_to_references(current_section_info_list, index_to_keep)
            current_section_content = update_citation_index(current_section_content, citation_mapping)
        if parent_section_name is None:
            parent_section_name = self.root.section_name
        article_dict = parse_article_into_dict(current_section_content)
        self.insert_or_create_section(article_dict=article_dict, parent_section_name=parent_section_name,
                                      trim_children=False)

    def get_outline_as_list(self, root_section_name: Optional[str] = None, add_hashtags: bool = False,
                            include_root: bool = True) -> List[str]:
        if root_section_name is None:
            section_node = self.root
        else:
            section_node = self.find_section(self.root, root_section_name)
            include_root = include_root or section_node != self.root.section_name
        if section_node is None:
            return []
        result = []

        def preorder_traverse(node, level):
            prefix = "#" * level if add_hashtags else ""
            result.append(f"{prefix} {node.section_name}".strip() if add_hashtags else node.section_name)
            for child in node.children:
                preorder_traverse(child, level + 1)

        if include_root:
            preorder_traverse(section_node, level=1)
        else:
            for child in section_node.children:
                preorder_traverse(child, level=1)
        return result

    def to_string(self) -> str:
        result = []

        def preorder_traverse(node, level):
            prefix = "#" * level
            result.append(f"{prefix} {node.section_name}".strip())
            result.append(node.content)
            for child in node.children:
                preorder_traverse(child, level + 1)

        for child in self.root.children:
            preorder_traverse(child, level=1)
        result = [i.strip() for i in result if i is not None and i.strip()]
        return "\n\n".join(result)

    def reorder_reference_index(self):
        ref_indices = []

        def pre_order_find_index(node):
            if node is not None:
                if node.content is not None and node.content:
                    ref_indices.extend(parse_citation_indices(node.content))
                for child in node.children:
                    pre_order_find_index(child)

        pre_order_find_index(self.root)
        ref_index_mapping = {}
        for ref_index in ref_indices:
            if ref_index not in ref_index_mapping:
                ref_index_mapping[ref_index] = len(ref_index_mapping) + 1

        def pre_order_update_index(node):
            if node is not None:
                if node.content is not None and node.content:
                    node.content = update_citation_index(node.content, ref_index_mapping)
                for child in node.children:
                    pre_order_update_index(child)

        pre_order_update_index(self.root)
        for url in list(self.reference["url_to_unified_index"]):
            pre_index = self.reference["url_to_unified_index"][url]
            if pre_index not in ref_index_mapping:
                del self.reference["url_to_unified_index"][url]
            else:
                self.reference["url_to_unified_index"][url] = ref_index_mapping[pre_index]

    def get_first_level_section_names(self) -> List[str]:
        return [i.section_name for i in self.root.children]

    @classmethod
    def from_outline_str(cls, topic: str, outline_str: str):
        lines = []
        try:
            lines = outline_str.split("\n")
            lines = [line.strip() for line in lines if line.strip()]
        except Exception:  # noqa: BLE001  (STORM's bare except)
            pass
        instance = cls(topic)
        if lines:
            adjust_level = lines[0].startswith("#") and lines[0].replace("#", "").strip().lower() == \
                topic.lower().replace("_", " ")
            if adjust_level:
                lines = lines[1:]
            node_stack = [(0, instance.root)]
            for line in lines:
                level = line.count("#") - adjust_level
                section_name = line.replace("#", "").strip()
                if section_name == topic:
                    continue
                new_node = ArticleSectionNode(section_name)
                while node_stack and level <= node_stack[-1][0]:
                    node_stack.pop()
                node_stack[-1][1].add_child(new_node)
                node_stack.append((level, new_node))
        return instance

    def prune_empty_nodes(self, node=None):
        if node is None:
            node = self.root
        node.children[:] = [child for child in node.children if self.prune_empty_nodes(child)]
        if (node.content is None or node.content == "") and not node.children:
            return None
        return node

    def post_processing(self):
        self.prune_empty_nodes()
        self.reorder_reference_index()
