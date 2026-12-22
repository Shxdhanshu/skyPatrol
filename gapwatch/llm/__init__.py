"""Everything that talks to a language model lives here, in this order:

client.py   sends one request: provider order, retries, time limit, daily cap, cost log
prompts.py  the exact instructions, with a version number
guard.py    checks what came back before anyone is allowed to use it
cache.py    never pays twice for the same question
jobs.py     the four jobs: read a frame, describe a picture, answer a question, polish the summary

Rule for all of them: the model describes, it never decides whether something is an alert.
If the model is missing, slow, out of quota or wrong, the offline version answers instead.
"""
