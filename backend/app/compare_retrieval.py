import time
from backend.app.services.retrieval import HybridRetriever

def run_retrieval_comparison():
    retriever = HybridRetriever()

    test_queries = [
        "What does Clause 12.1 say regarding limitation of liability cap?",
        "What are the pre-clearance rules for trading during blackout window?",
        "What is the limitation period for commercial suits under Indian law?",
        "Section 12A commercial mediation requirements before filing suit",
        "Patent and invention disclosure assignment obligations for employees"
    ]

    print("=====================================================================")
    print("RETRIEVAL ABLATION COMPARISON: DENSE vs HYBRID vs HYBRID + RERANK")
    print("=====================================================================\n")

    for q in test_queries:
        print(f"Query: \"{q}\"")
        
        # Dense only
        dense_results = retriever.retrieve(q, role="general_counsel", matters=["*"], top_k=3, mode="dense")
        dense_docs = [f"{c['source_document']} ({c['section_title']})" for c in dense_results]
        
        # Hybrid (Dense + Sparse BM25/Splade)
        hybrid_results = retriever.retrieve(q, role="general_counsel", matters=["*"], top_k=3, rerank_top_k=3, mode="hybrid")
        hybrid_docs = [f"{c['source_document']} ({c['section_title']})" for c in hybrid_results]

        # Hybrid + Cross-Encoder Rerank
        rerank_results = retriever.retrieve(q, role="general_counsel", matters=["*"], top_k=10, rerank_top_k=3, mode="hybrid_rerank")
        rerank_docs = [f"{c['source_document']} ({c['section_title']})" for c in rerank_results]

        print(f"  - Dense Only:       {dense_docs}")
        print(f"  - Hybrid Search:    {hybrid_docs}")
        print(f"  - Hybrid + Rerank:  {rerank_docs}\n")

if __name__ == "__main__":
    run_retrieval_comparison()
