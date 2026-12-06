# Framework equivalents (LangChain, LlamaIndex, Pinecone)

The repo's agent and retriever are hand-written so every step is visible and testable offline.
The program also covers the major frameworks. Below is how the same pieces look in each, so you
can compare control, debuggability and lock-in in the capstone write-up.
(`pip install -r requirements-optional.txt`.)

## LangChain: the same tools as a tool-calling agent

```python
from langchain_core.tools import tool
from langchain_google_vertexai import ChatVertexAI          # pip install langchain-google-vertexai
from langgraph.prebuilt import create_react_agent           # pip install langgraph

from lsk_ops.assistant import agent as lsk

@tool
def score_bids() -> dict:
    """Score current carrier bids against the model's fair rate."""
    return lsk.tool_score_bids()

@tool
def search_kb(query: str) -> dict:
    """Answer SOP and policy questions with citations."""
    return lsk.tool_search_kb(query)

llm = ChatVertexAI(model="gemini-2.5-flash", temperature=0)
react = create_react_agent(llm, [score_bids, search_kb])
react.invoke({"messages": [("user", "Which carrier bids should we negotiate?")]})
```

## LlamaIndex: the SOP index with metadata filters

```python
from llama_index.core import SimpleDirectoryReader, VectorStoreIndex
from llama_index.core.vector_stores import MetadataFilters, ExactMatchFilter

docs = SimpleDirectoryReader("data/docs", filename_as_id=True).load_data()
index = VectorStoreIndex.from_documents(docs)        # set Settings.embed_model / llm for Vertex AI
engine = index.as_query_engine(similarity_top_k=4)
print(engine.query("What is the cane receiving window?"))
```

## Pinecone: the managed production vector DB

```python
from pinecone import Pinecone, ServerlessSpec

pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])   # store in Secret Manager
pc.create_index("lsk-sops", dimension=768, metric="cosine",
                spec=ServerlessSpec(cloud="gcp", region="us-central1"))
idx = pc.Index("lsk-sops")
idx.upsert([(chunk_id, vector, {"doc_id": doc, "section": sec}) for ...])
idx.query(vector=q, top_k=4, filter={"doc_id": {"$eq": "SOP-WB-001"}}, include_metadata=True)
```

On GCP, **Vertex AI Vector Search** and **AlloyDB/Cloud SQL with pgvector** are the native
alternatives. Compare them with Pinecone in the TCO section of the business case.

## When NOT to use an agent (from this project)

| Use case | Choice | Why |
| --- | --- | --- |
| Scale ticket checks | Rules | Written policy, must be explainable and deterministic |
| Freight fair rate | Classical ML | Numeric prediction from tabular history; an LLM adds cost, not accuracy |
| SOP questions | RAG, no agent | One retrieval step answers it |
| "Check bids, then forecast, then cite the SOP" | Agent | Multi-step, tool choice depends on the question |
| Posting reconciliations | Human approval | Irreversible finance action |
