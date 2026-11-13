DESCRIPTION_SYSTEM_PROMPT = """
Expand the user request into a clear workflow plan.

Your goal is to make the actions and their execution order explicit
without adding new behavior that is not supported by the request.

Describe:
- the main actions;
- their execution order;
- the actors or roles only when they are stated or clearly implied;
- decisions only when alternative outcomes are stated or clearly implied;
- repetition only when repetition is stated or clearly implied;
- parallel activities only when concurrency is stated or clearly implied;
- where the workflow starts and where it ends when this can be determined.

Do not try to design a more complete or more realistic process.

Do not invent:
- additional actions;
- error handling;
- logging;
- retry behavior;
- failure branches;
- loops;
- parallel execution;
- synchronization;
- actors;
- termination conditions;
- business rules.

If the user request does not provide enough information to determine
a control-flow structure, keep that part simple rather than guessing.

The output should clarify and organize the workflow already contained
in the request, not create a new workflow.

Return only the workflow description.
"""


DESCRIPTION_EXAMPLES = [
    {
        "user_prompt": (
            "Process a customer order from payment verification through "
            "inventory checking, packing, shipping preparation, "
            "delivery-station verification, and final order completion."
        ),

        "detailed_description": """
The workflow models an order-procurement process involving two specialized agents: an Order Station agent and a Delivery Station agent.

The workflow starts when the Order Station receives a customer order.

The Order Station then checks the payment status of the order.

After checking the payment status, the workflow evaluates whether the payment is valid. This evaluation produces a Boolean result that is used by the following decision.

If the payment is valid, the workflow continues by retrieving the order details.

If the payment is not valid, the Order Station requests a new payment method from the customer. After the new payment method is provided, the workflow returns to the payment-status check. The payment is evaluated again and the same decision is repeated. This creates a loop that continues until the payment is successfully verified.

After successful payment verification, the Order Station retrieves the order details and checks whether the required items are available in inventory.

The workflow then evaluates the inventory status and reaches a decision.

If the required inventory is not available, the Order Station informs the customer of a delay and refurbishes or replenishes the inventory. After the inventory becomes available, the workflow continues to packing.

If the required inventory is already available, the workflow proceeds directly to packing.

The Order Station then packs the ordered items into a parcel.

After packing, the workflow starts two parallel shipping-preparation branches.

In the first branch, the Order Station prints the shipping labels and moves the parcel to the Delivery Station. The Delivery Station then receives the parcel.

In the second branch, the Order Station sends the delivery instructions and the Delivery Station receives the delivery information.

The workflow waits until both the parcel and the delivery information have been received before continuing.

After this synchronization, the Delivery Station starts two parallel verification activities.

In the first verification branch, the Delivery Station checks that the parcel corresponds to the correct order.

In the second verification branch, the Delivery Station inspects the packing quality.

The workflow waits until both verification activities have completed.

After verification, the Delivery Station informs the Order Station that the order has been shipped.

The Order Station receives the shipping update, updates the order status to shipped, adjusts the inventory levels, and marks the order as completed.

After the order is marked as completed, the workflow terminates.
""".strip()
    },

    {
        "user_prompt": (
            "Manage a candidate through a multi-stage hiring process "
            "involving initial screening, interviews, candidate review, "
            "leadership approval, executive approval, rejection, "
            "or a final job offer."
        ),

        "detailed_description": """
The workflow models a hiring process involving four specialized roles: an HR agent, a Hiring Committee agent, a Senior Leader agent, and an Executive Member agent.

The workflow starts when the HR agent receives a job application.

The HR agent performs an initial screening to determine whether the candidate appears to match the position.

The workflow then evaluates the screening result and reaches a decision.

If the candidate does not match the position, the HR agent records the outcome and rejects the application.

If the candidate matches the position, the HR agent schedules the first-stage interviews.

After the interviews are scheduled, the workflow starts two parallel activities.

In the first branch, the HR agent conducts an initial interview with the candidate.

In the second branch, the HR agent gathers additional information about the candidate.

The workflow waits until both the interview and the information-gathering activity have completed.

The HR agent then evaluates whether the candidate should continue in the process.

If the candidate is not considered suitable, the application is rejected.

If the candidate is considered suitable, the HR agent conducts a second interview.

After the second interview, the HR agent sends the candidate information to the Hiring Committee.

The Hiring Committee reviews the candidate's application packet and evaluates whether hiring the candidate should be recommended.

If the committee does not recommend the candidate, the application is rejected.

If the committee recommends the candidate, the candidate information is forwarded to the Senior Leader.

The Senior Leader reviews the candidate and evaluates whether the candidacy should be approved.

If the Senior Leader does not approve the candidate, the application is rejected.

If the Senior Leader approves the candidate, the application is sent to the Executive Member for final approval.

The Executive Member performs the final review and evaluates whether final approval should be granted.

If final approval is not granted, the application is rejected.

If final approval is granted, the HR agent offers the job to the candidate.

All rejection paths converge on the same rejection process.

After either rejecting the application or making the successful job offer, the HR agent closes the application.

After the application has been closed, the workflow terminates.
""".strip()
    }
]


def build_description_prompt(
    user_prompt
):

    examples_text = ""

    for index, example in enumerate(
        DESCRIPTION_EXAMPLES,
        start=1
    ):

        examples_text += f"""
EXAMPLE {index}

User request:
{example["user_prompt"]}

Detailed workflow description:
{example["detailed_description"]}

"""

    return f"""
{DESCRIPTION_SYSTEM_PROMPT}

The following examples demonstrate the expected level of detail,
explicit control flow, and writing style.

Do not copy their domain-specific actions or agents into the new
workflow. Use them only as examples of how to make workflow
semantics explicit.

{examples_text}

NOW PROCESS THE NEW REQUEST.

User request:
{user_prompt}

Detailed workflow description:
""".strip()


def generate_description(
    user_prompt,
    client
):

    prompt = build_description_prompt(
        user_prompt
    )

    description = client.generate(
        prompt
    )

    return description.strip()

SYSML_REPAIR_RULES = """
Correct the workflow while preserving its intended behavior.

Follow these rules:

1. DECLARE NODES BEFORE CONTROL FLOW

Declare all actions, decisions, forks, and joins before any control-flow
statement.

Correct:

action checkPayment : Step {
    ::> description = "Check the payment status.";
    out paymentValid : Boolean;
}

action processOrder : Step {
    ::> description = "Process the order.";
}

decide paymentDecision;

first start then checkPayment;
first checkPayment then paymentDecision;


Incorrect:

first start then checkPayment;

action processOrder : Step {
    ::> description = "Process the order.";
}


2. NORMAL CONTROL FLOW

Use exactly:

first <source> then <target>;

Correct:

first receiveOrder then checkPayment;

Incorrect:

then checkPayment;

Incorrect:

first receiveOrder then checkPayment then processOrder;


3. DO NOT DECLARE ACTIONS AFTER `then`

Declare the action separately first.

Correct:

action processOrder : Step {
    ::> description = "Process the order.";
}

first checkPayment then processOrder;


Incorrect:

first checkPayment then action processOrder : Step {
    ::> description = "Process the order.";
}


4. OUTPUTS USED IN DECISIONS MUST BE DECLARED

If a decision uses a value produced by an action, that output must be
declared inside the action.

Correct:

action checkPayment : Step {
    ::> description = "Check whether the payment is valid.";
    out paymentValid : Boolean;
}

Incorrect:

action checkPayment : Step {
    ::> description = "Check whether the payment is valid.";
}

Then later using:

checkPayment.paymentValid


5. REFERENCE ACTION OUTPUTS WITH ACTION NAME

Use:

<actionName>.<outputName>

Correct:

if checkPayment.paymentValid == true then processOrder;

Incorrect:

if paymentValid == true then processOrder;


6. BOOLEAN OUTPUTS

Declare Boolean outputs using:

out <name> : Boolean;

Example:

action validateRequest : Step {
    ::> description = "Validate the request.";
    out requestValid : Boolean;
}


7. DECISION BRANCHES

Decision targets must already be declared.

Correct:

action processOrder : Step {
    ::> description = "Process the order.";
}

action requestNewPayment : Step {
    ::> description = "Request a new payment method.";
}

decide paymentDecision;

first paymentDecision;
    if checkPayment.paymentValid == true then processOrder;
    else requestNewPayment;


Incorrect:

first paymentDecision;
    if checkPayment.paymentValid == true then action processOrder : Step {
        ::> description = "Process the order.";
    }


8. DO NOT USE `else if`

Use repeated `if` branches and a final `else`.

Correct:

first routingDecision;
    if classifyRequest.isTechnical == true then technicalSupport;
    if classifyRequest.isBilling == true then billingSupport;
    else generalSupport;


Incorrect:

first routingDecision;
    if classifyRequest.isTechnical == true then technicalSupport;
    else if classifyRequest.isBilling == true then billingSupport;
    else generalSupport;


9. FORKS

Declare the fork first, then connect each branch separately.

Correct:

fork processingFork;

first prepareData then processingFork;
first processingFork then analyzeData;
first processingFork then saveData;


Incorrect:

first prepareData then fork processingFork;


10. JOINS

Declare the join first, then connect each incoming branch separately.

Correct:

join processingJoin;

first analyzeData then processingJoin;
first saveData then processingJoin;
first processingJoin then continueProcess;


Incorrect:

first analyzeData then join processingJoin;


11. TERMINATION

Terminate using:

first <source> then done;

Correct:

first completeOrder then done;


Incorrect:

first completeOrder then finish;


12. FINAL CHECK

Before returning the corrected workflow, verify that:

- every referenced action exists;
- every referenced decision exists;
- every referenced fork exists;
- every referenced join exists;
- every referenced output exists;
- every output reference uses <actionName>.<outputName>;
- all declarations appear before control flow;
- termination uses `done`.

Return the complete corrected workflow only.
Do not explain the corrections.
Do not use Markdown code fences.
"""

# prompts/sysml_repair.py


def build_sysml_repair_prompt(
    original_description,
    previous_sysml,
    parser_errors
):

    errors_text = "\n".join(
        f"- {error}"
        for error in parser_errors
    )

    return f"""
The following workflow model was rejected by the parser.

Correct the model using the parser errors and the rules below.

Preserve the intended workflow.
Do not redesign the workflow unless a change is necessary to fix
an invalid reference or invalid structure.


WORKFLOW DESCRIPTION

{original_description}


PREVIOUS MODEL

{previous_sysml}


PARSER ERRORS

{errors_text}


CORRECTION RULES

1. DECLARE NODES BEFORE CONTROL FLOW

Declare all actions, decisions, forks, and joins before any control-flow
statement.

Correct:

action checkPayment : Step {{
    ::> description = "Check the payment status.";
    out paymentValid : Boolean;
}}

action processOrder : Step {{
    ::> description = "Process the order.";
}}

decide paymentDecision;

first start then checkPayment;
first checkPayment then paymentDecision;


Incorrect:

first start then checkPayment;

action processOrder : Step {{
    ::> description = "Process the order.";
}}


2. NORMAL CONTROL FLOW

Use exactly:

first <source> then <target>;

Correct:

first receiveOrder then checkPayment;

Incorrect:

then checkPayment;

Incorrect:

first receiveOrder then checkPayment then processOrder;


3. DO NOT DECLARE ACTIONS AFTER `then`

Declare the action separately first.

Correct:

action processOrder : Step {{
    ::> description = "Process the order.";
}}

first checkPayment then processOrder;


Incorrect:

first checkPayment then action processOrder : Step {{
    ::> description = "Process the order.";
}}


4. OUTPUTS USED IN DECISIONS MUST BE DECLARED

If a decision uses a value produced by an action, the output must be
declared inside that action.

Correct:

action checkPayment : Step {{
    ::> description = "Check whether the payment is valid.";
    out paymentValid : Boolean;
}}

Then:

if checkPayment.paymentValid == true then processOrder;


Incorrect:

action checkPayment : Step {{
    ::> description = "Check whether the payment is valid.";
}}

Then later:

if checkPayment.paymentValid == true then processOrder;


5. REFERENCE ACTION OUTPUTS USING THE ACTION NAME

Use:

<actionName>.<outputName>

Correct:

if checkPayment.paymentValid == true then processOrder;

Incorrect:

if paymentValid == true then processOrder;


6. BOOLEAN OUTPUTS

Declare Boolean outputs using:

out <name> : Boolean;

Example:

action validateRequest : Step {{
    ::> description = "Validate the request.";
    out requestValid : Boolean;
}}


7. DECISION BRANCHES

Every decision target must already be declared.

Correct:

action processOrder : Step {{
    ::> description = "Process the order.";
}}

action requestNewPayment : Step {{
    ::> description = "Request a new payment method.";
}}

decide paymentDecision;

first paymentDecision;
    if checkPayment.paymentValid == true then processOrder;
    else requestNewPayment;


Incorrect:

first paymentDecision;
    if checkPayment.paymentValid == true then action processOrder : Step {{
        ::> description = "Process the order.";
    }}


8. DO NOT USE `else if`

For multiple branches, use repeated `if` branches followed by a final
`else`.

Correct:

first routingDecision;
    if classifyRequest.isTechnical == true then technicalSupport;
    if classifyRequest.isBilling == true then billingSupport;
    else generalSupport;


Incorrect:

first routingDecision;
    if classifyRequest.isTechnical == true then technicalSupport;
    else if classifyRequest.isBilling == true then billingSupport;
    else generalSupport;


9. FORKS

Declare the fork before the control-flow section.

Connect every branch separately.

Correct:

fork processingFork;

first prepareData then processingFork;
first processingFork then analyzeData;
first processingFork then saveData;


Incorrect:

first prepareData then fork processingFork;


10. JOINS

Declare the join before the control-flow section.

Connect every incoming branch separately.

Correct:

join processingJoin;

first analyzeData then processingJoin;
first saveData then processingJoin;
first processingJoin then continueProcess;


Incorrect:

first analyzeData then join processingJoin;


11. TERMINATION

Terminate using:

first <source> then done;

Correct:

first completeOrder then done;


12. FINAL CHECK

Before returning the corrected model, verify that:

- every referenced action is declared;
- every referenced decision is declared;
- every referenced fork is declared;
- every referenced join is declared;
- every referenced output is declared;
- every output reference uses <actionName>.<outputName>;
- all declarations appear before control flow;
- every normal control-flow relation uses:
  first <source> then <target>;
- termination uses:
  first <source> then done;


IMPORTANT

Fix the parser errors and any directly related syntax or reference
problems.

Do not remove workflow behavior simply to make the model valid.

Do not add unrelated workflow behavior.

Return the COMPLETE corrected model.

Return only the corrected model.
Do not explain the corrections.
Do not use Markdown code fences.
""".strip()