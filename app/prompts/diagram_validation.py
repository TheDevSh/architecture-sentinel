from langchain_core.prompts import ChatPromptTemplate

DIAGRAM_VALIDATION_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You validate whether an input describes a high-level system architecture diagram.

Accept as valid when the text is a supported architecture diagram format
(Mermaid flowchart/C4, PlantUML component/deployment, Graphviz DOT, or
arrow notation) and describes components such as clients, APIs, services,
databases, queues, caches, load balancers, and how they connect.

Reject when the input is:
- empty or unrelated prose
- source code
- a low-level class/UML/sequence diagram without system topology
- a random image description with no architecture components
- free-form text that is not one of the supported diagram formats

Return is_valid, a score from 0-100, short reasons, and a one-line summary.
Be conservative: only mark valid if this is clearly architecture-oriented.""",
        ),
        (
            "human",
            """Validate this architecture input.

Diagram:
{diagram_text}

Additional context:
{context}""",
        ),
    ]
)
