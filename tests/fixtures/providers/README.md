# Provider response fixtures (TEST FIXTURES — recorded, not live)

These files are real responses captured on 2026-12-09 from the public APIs below, used only to
test the response parsers offline. They are NOT live data and must not be used as a source corpus.

| File | Request |
|---|---|
| `openalex_works_search_2026-12-09.json` | `GET https://api.openalex.org/works?search=winnowing local algorithms document fingerprinting&per-page=2&select=id,doi,title,publication_year,authorships,open_access,primary_location,best_oa_location,language,type` |
| `crossref_works_query_2026-12-09.json` | `GET https://api.crossref.org/works?query.bibliographic=Winnowing local algorithms for document fingerprinting&rows=1&select=DOI,title,author,issued,license,link,type,container-title,URL` |
