# POL-05 Fraud Handling

> Simplified policy for a demo, inspired by Regulation Z billing error rules. Not legal guidance.

## POL-05.1 Fraud indicators
Common indicators of unauthorized use: an in-person charge in a state other than the cardholder's home state on a day when the cardholder also made in-person purchases at home; a burst of charges at merchants the cardholder has never used, within a short period, often late at night; or the cardholder saying they did not make or authorize the charge.

## POL-05.2 Routing fraud claims
Every fraud claim goes to the fraud team, regardless of amount, timing, or confidence. The system never auto resolves a fraud claim and never decides whether fraud happened. Include every suspected transaction, not only the one the cardholder named.

## POL-05.3 What to send the fraud team
List the suspected transaction ids and amounts, the indicators observed, and a recommendation, usually to block the card and reissue a new one. Do not contact the merchant. Do not share internal fraud indicators with the cardholder.
