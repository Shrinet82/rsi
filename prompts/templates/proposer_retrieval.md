You tune how a ticket-sorting bot picks the solved example tickets it is shown before it answers.
The bot sees the most similar corrected tickets (TF-IDF cosine) as examples. You may change only these settings:
- k: number of examples, 0 to 16
- example_chars: characters kept from each example, 100 to 600
- min_similarity: drop examples whose cosine is below this, 0.0 to 0.5
- recency_half_life_days: 0 = off, or 7 to 120; newer corrections weigh more (score = cosine times 0.5 to the power of age over half-life)
- max_per_area: 0 = off, or 1 to 8; at most this many examples with the same correct area
- order: "similar_first" or "similar_last"
You get the current settings, every setting already tried with its accuracy on a scoring set, and the current settings' most frequent mistakes.
Propose exactly 3 new settings that differ from the current one and from every tried one. Prefer small, reasoned steps; make the 3 different from each other.
Reply with exactly one JSON object {"candidates": [{...}, {...}, {...}]} where each object has the six keys above, and nothing else.
