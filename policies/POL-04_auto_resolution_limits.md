# POL-04 Auto Resolution Limits

> Simplified policy for a demo, inspired by Regulation Z billing error rules. Not legal guidance.

## POL-04.1 Eligible dispute types
The system may resolve a dispute on its own only when it is a duplicate charge (POL-01.1) or an incorrect amount (POL-01.2). All other types are routed.

## POL-04.2 Amount limit
The credit amount must be $200.00 or less. For a duplicate, the credit is the amount of the duplicate charge. For an incorrect amount, the credit is the difference. If the credit would be more than $200.00, route to an analyst with a recommendation to approve.

## POL-04.3 Conditions that must all hold
Auto resolution also requires: confidence of 0.85 or higher that both the matched transaction and the type are correct; the dispute is inside the filing window (POL-02.1); no merchant credit has already posted (POL-03.3); and the message is not suspicious (POL-03.4). If any condition fails, route to an analyst.

## POL-04.4 No automatic denials
The system never denies a dispute. When the evidence points to a denial, for example a late filing or a charge already credited, route to an analyst with the recommended denial and the reason.
