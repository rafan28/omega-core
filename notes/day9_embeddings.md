1. What does an embedding model take as input and what does it return?
Input

An embedding model takes data that has meaning as input.

For Omega Core, that could be:

An activity log
A sentence
A document
A paragraph
A user query

Examples:

Worked on Docker for 2 hours.
Studied machine learning embeddings.
What was I working on yesterday?
What happens inside?

The embedding model has been trained to understand relationships between words and concepts.

It converts the text into a list of numbers called a vector.

Example:

Input:

Worked on Docker today.

Output (simplified):

[0.42, -0.18, 0.77, 0.09, ...]

In reality, the vector may have:

384 numbers
768 numbers
1024 numbers
1536 numbers

depending on the model.

Each number by itself doesn't have a human-readable meaning. Together, they represent the semantic meaning of the text.

Why?

The embedding model tries to place similar ideas close together in a high-dimensional space.

For example:

Docker
Containers
Kubernetes

will produce vectors that are close together.

Whereas:

Football
Cooking
Movies

will end up much farther away.

2. Why is cosine similarity used instead of just subtracting the vectors?

This is a very common question.

The key idea is:

We usually care about meaning, not the absolute size of the vector.

Imagine these two vectors:

A = [1,2]

B = [2,4]

Notice:

B = 2 × A

They're pointing in exactly the same direction.

They represent essentially the same concept.

If we simply subtract them:

B - A

=

[1,2]

The difference isn't zero, so subtraction suggests they're different.

But semantically they're the same.

Cosine similarity ignores the length of the vectors.

It only asks:

Are they pointing in the same direction?

If yes:

Cosine similarity ≈ 1

which correctly tells us they're very similar.

Think of two arrows.

Small arrow:

→

Large arrow:

────────→

Different lengths.

Same direction.

Cosine similarity says:

Same meaning.

Now imagine:

→

and

↑

They're perpendicular.

Cosine similarity:

0

Meaning:

Not related.

So cosine similarity focuses on direction, which corresponds much better to semantic similarity than simple subtraction.

3. You have 500 activity log entries in SQLite. A user asks:

"What was I working on related to machine learning?"

How would Omega Core answer?

Let's walk through it.

Step 1

Jarvis receives the question.

What was I working on related to machine learning?

At this point, it's just plain text.

Step 2

Jarvis converts the question into an embedding.

Now instead of text, it has a vector representing the meaning of the question.

Think:

Question

↓

Embedding Vector
Step 3

Earlier, when each activity log was created, Jarvis already generated and stored an embedding for it.

For example:

Activity log:

Worked on Docker.

Stored as:

Text

+

Embedding

Another:

Implemented neural network.

Stored as:

Text

+

Embedding

This means Jarvis does not have to regenerate embeddings for all 500 logs every time you ask a question. They were created once when the logs were stored.

Step 4

Jarvis compares the embedding of the user's question with the embedding of each stored activity log.

For every comparison, it calculates a cosine similarity score.

Example:

Activity 1
Worked on Docker

Similarity: 0.18
Activity 2
Implemented neural network

Similarity: 0.96
Activity 3
Read machine learning paper

Similarity: 0.93
Activity 4
Played Minecraft

Similarity: 0.04

Each score tells Jarvis how closely that activity matches the meaning of the user's question.

Step 5

Jarvis sorts all 500 activities by similarity score.

The most relevant ones rise to the top.

For example:

1. Neural network implementation
0.96

2. Machine learning paper
0.93

3. TensorFlow tutorial
0.90

4. Docker setup
0.18
Step 6

Instead of sending all 500 logs to the LLM, Jarvis only sends the most relevant ones—perhaps the top 5 or top 10.

This keeps the context small and focused.

Step 7

The LLM receives:

The user's original question.
The retrieved activity logs.

The LLM's job is no longer to search—it simply reads the relevant logs and writes a natural-language answer.

For example:

Last week you spent most of your machine learning time implementing a neural network, reading a paper on embeddings, and working through a TensorFlow tutorial.

Step 8

Jarvis displays the answer to the user.

The Important Realization

Notice that the LLM never searched the database.

Instead:

SQLite
        │
        ▼
Embedding Search
        │
        ▼
Top 5 Results
        │
        ▼
LLM
        │
        ▼
Natural-language answer

The retrieval system finds the relevant information, and the LLM explains it. That's the essence of Retrieval-Augmented Generation (RAG), and it's the architecture you'll be building into Omega Core.