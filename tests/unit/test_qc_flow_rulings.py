"""Keep explicit rulings in the question and conclusion flow."""
import pytest

from app.services.step4_synthesis.step4_data_helpers import (
    _classify_board_ruling, _classify_conclusion_type,
)


@pytest.mark.parametrize(('answer', 'expected'), [
    ('It would not be ethical for L to proceed. The engineer cannot ethically do so.', 'unethical'),
    ('It would be ethical for D to accept employment.', 'ethical'),
    ('Inasmuch as no contractual prohibition exists, it would be ethical for D to accept.', 'ethical'),
    ('As to whether it would be ethical for D to participate, the answer is mixed.', 'mixed'),
    ('It would be ethical for D to accept. It would not be ethical for D to disclose.', 'mixed'),
    ('It was not unethical for L to cease work.', 'ethical'),
    ('It was not ethical for A to approve the plans.', 'unethical'),
    ('It is not ethical for A to proceed.', 'unethical'),
    ('It is ethical for A to contact the town.', 'ethical'),
    ('It is not unethical for A to serve.', 'ethical'),
    ('It would not be unethical for A to enter the competition.', 'ethical'),
    ('It would be unethical for B to perform the work.', 'unethical'),
    ('It is ethical for A to notify B. It was not ethical for B to proceed.', 'mixed'),
    ('It was ethical for A to recommend the method if justified. '
     'A gave no reasons. Consequently, A’s conduct was unethical.', 'mixed'),
    ('It was not unethical per se. The misuse was unethical.', 'mixed'),
    ('L should review the design.', 'recommendation'),
    ('The question is whether it would be ethical for D to accept.', 'unclear'),
    ('Would it be ethical for D to accept?', 'unclear'),
    ('The answer is mixed because each assignment poses a different question.', 'mixed'),
])
def test_classify_flow_answer(answer, expected):
    assert _classify_conclusion_type(answer) == expected


@pytest.mark.parametrize(('answer', 'expected'), [
    ('Situation 1. A’s actions were not consistent with the NSPE Code of Ethics.'
     'Situation 2. A’s actions were consistent with the NSPE Code of Ethics.', 'mixed'),
    ('The first statement was not unethical. The second became unethical.', 'mixed'),
    ('They did not violate the Code generally, but they were in violation of the Code here.', 'mixed'),
    ('They violated the spirit of the rules, although the evidence does not prove a breach.', 'mixed'),
    ('B’s disclosure was not consistent with the Code.', 'unethical'),
    ('A did not fulfill her ethical obligations.', 'unethical'),
    ('The principals acted unethically.', 'unethical'),
    ('It would not have been ethical to issue the permit.', 'unethical'),
    ('It was imprudent but not unethical to withhold that information.', 'ethical'),
    ('The witnesses were not unethical in testifying.', 'ethical'),
    ('A was not in violation of the Code.', 'ethical'),
    ('The Board was split and could not reach agreement.', 'unclear'),
    ('Was it ethical to participate?', 'unclear'),
    ('It was not unethical per se. The misuse was unethical.', 'mixed'),
    ('A should investigate the equipment.', 'recommendation'),
])
def test_board_ruling_preserves_the_scope_of_the_finding(answer, expected):
    assert _classify_board_ruling(answer) == expected
