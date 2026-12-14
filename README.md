# Cortex

A simple attempt at building a personal research and study agent. Initial part at this moment just has a very basic rag pipeline with an ingester and a Weaviate db as a vector store.

## Things to add
1. ~~Web search~~
2. ~~Tools to OpenAI and try it~~
3. ~~Add extra tools~~
4. ~~Agentic loop~~
5. ~~LangGraph agent~~
6. Monitoring and observability
7. ~~Guardrails~~
8. ~~Prompt injection~~
9. ~~Evals~~
10. Chunking strategies
11. Production architecture (S3 and SQS to offload and store items)
12. Long term memory
13. Redis locks for thread_id
14. flashcard tools
15. query rewriting for retrieval (if needed)
16. Dockerise and set up CI/CD

the agent implemented atp is a very simple one and could be prone to mistakes.

In a proper agentic system (since this is a study agent)

- All our notes must be ingested along with whatever we upload to the agent
- ~~any changes to notes will require that note to be ** re-indexed **~~ 
- we would also need to have context across questions (checkpointing and LTM and STM)
- Human in the loop etc for sensitive actions
- memory across chats and checkpointers etc
- complex parsing
- handling costs

## Architecture as of now

<table>

  <tr>
    <td align="center"><strong>App's agent loop</strong></td>
    <td align="center"><strong>Ingestion and embedding pipeline</strong></td>
  </tr>

  <tr>
    <td width="50%">
      <img src="docs/app.png" width="100%" />
    </td>
    <td width="50%">
      <img src="docs/ingestion.png" width="100%" />
    </td>

  </tr>

</table>