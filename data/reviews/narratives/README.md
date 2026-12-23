# Case review records

Each file records the changes applied to a group of cases in development. The first file covers the three initial groups of five. Later groups include an independent review of the Toulmin arguments on the decision cards.

The case number identifies the record. The source and response hashes identify the opinion text and the original narrative response. For each reviewed narrative or revised Toulmin argument, the file gives the SHA-256 digest before and after review and a list of changes. Each change pairs a path relative to the named object with its replacement value. Integers identify list positions, starting at zero. The digests use UTF-8 JSON with sorted keys, Unicode characters and no extra spaces. The ontology hashes cover the complete case files.

The application reads the saved summaries and decision records. These files document the review. Checking out a commit leaves the databases and the OntServe case files unchanged. Use the corresponding restore point and the verified review plans for recovery.
