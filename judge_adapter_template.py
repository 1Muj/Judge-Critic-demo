"""Replace only this boundary with the actual Judge demo's API or function.

Never configure this template for production: it intentionally stops execution.
"""


def judge(payload, evidence):
    """Return the actual Judge JSON, or raise if the Judge call fails.

    payload: the original Critic request (inputId, type, html, generationPrompt...).
    evidence: original evidence including screenshot dataUrl and operation records.
    Map these to the Judge demo's real input here. Judge runs BEFORE Critic.
    Validate the real demo's output schema here before returning its JSON object.
    """
    raise NotImplementedError('等待接入真实 Judge demo；此模板不生成模拟评价')
