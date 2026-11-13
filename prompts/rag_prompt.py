from typing import List, Dict



# FIXED_EXAMPLES = [
#     {
#         "input": """
# The workflow starts at the initial node and proceeds to an action named receiveSupportRequest. This action receives a customer support request.
#
# After receiveSupportRequest completes, the workflow executes classifyRequest. The classifyRequest action analyzes the request and produces a String output named requestType. The value of requestType identifies whether the request concerns "technical", "billing", or another unsupported category.
#
# After classifyRequest completes, the workflow reaches a decision node named requestTypeDecision.
#
# If classifyRequest.requestType is equal to "technical", the workflow proceeds to an action named diagnoseTechnicalIssue. This action analyzes the technical problem and produces a Boolean output named resolved indicating whether the issue was successfully resolved.
#
# After diagnoseTechnicalIssue completes, the workflow reaches a decision node named technicalResolutionDecision. If diagnoseTechnicalIssue.resolved is true, the workflow executes prepareTechnicalResolution, which prepares the successful technical response. Otherwise, the workflow executes escalateTechnicalIssue, which prepares the issue for escalation to a specialist.
#
# Both prepareTechnicalResolution and escalateTechnicalIssue proceed to a common final join named joinEnd.
#
# If classifyRequest.requestType is equal to "billing", the workflow proceeds to an action named retrieveBillingInformation. This action retrieves the relevant billing information.
#
# After retrieveBillingInformation completes, the workflow reaches a fork node named billingFork. The fork creates two parallel branches.
#
# In the first parallel branch, the workflow executes verifyPaymentHistory, which verifies the customer's payment history and produces a Boolean output named paymentHistoryValid.
#
# In the second parallel branch, the workflow executes verifyAccountStatus, which verifies the customer's account status and produces a Boolean output named accountActive.
#
# The first branch proceeds to a decision node named paymentHistoryDecision. If verifyPaymentHistory.paymentHistoryValid is true, the branch proceeds to a synchronization join named billingVerificationJoin. Otherwise, it proceeds to joinEnd.
#
# The second branch proceeds to a decision node named accountStatusDecision. If verifyAccountStatus.accountActive is true, the branch proceeds to the same billingVerificationJoin. Otherwise, it proceeds to joinEnd.
#
# The workflow waits at billingVerificationJoin until both successful billing verification branches have completed.
#
# After billingVerificationJoin, the workflow executes prepareBillingResponse, which prepares the billing support response. This action then proceeds to joinEnd.
#
# For every other value of classifyRequest.requestType, the workflow executes sendUnsupportedRequestMessage, which informs the customer that the request category is not supported. This action also proceeds to joinEnd.
#
# All terminal branches converge at joinEnd. After joinEnd, the workflow terminates.
# """.strip(),
#
#         "target": """
# private import MOSAICO::*;
# private import ScalarValues::*;
#
# package CustomerSupportWorkflow {
#
#     action def HandleSupportRequest {
#
#         first start;
#
#         then action receiveSupportRequest : Step {
#             ::> description = "Receive a customer support request.";
#         }
#
#         then action classifyRequest : Step {
#             ::> description = "Analyze the customer support request and determine its category.";
#             out requestType : String;
#         }
#
#         decide requestTypeDecision;
#
#         first classifyRequest then requestTypeDecision;
#
#         first requestTypeDecision;
#             if classifyRequest.requestType == "technical" then diagnoseTechnicalIssue;
#             if classifyRequest.requestType == "billing" then retrieveBillingInformation;
#             else sendUnsupportedRequestMessage;
#
#
#         action diagnoseTechnicalIssue : Step {
#             ::> description = "Analyze the technical problem and determine whether it can be resolved.";
#             out resolved : Boolean;
#         }
#
#         decide technicalResolutionDecision;
#
#         first diagnoseTechnicalIssue then technicalResolutionDecision;
#
#         first technicalResolutionDecision;
#             if diagnoseTechnicalIssue.resolved == true then prepareTechnicalResolution;
#             else escalateTechnicalIssue;
#
#
#         action prepareTechnicalResolution : Step {
#             ::> description = "Prepare a successful response describing the technical resolution.";
#         } then joinEnd;
#
#
#         action escalateTechnicalIssue : Step {
#             ::> description = "Prepare the unresolved technical issue for escalation to a specialist.";
#         } then joinEnd;
#
#
#         action retrieveBillingInformation : Step {
#             ::> description = "Retrieve the billing information relevant to the customer request.";
#         }
#
#         then fork billingFork;
#
#
#         action verifyPaymentHistory : Step {
#             ::> description = "Verify the customer's payment history.";
#             out paymentHistoryValid : Boolean;
#         }
#
#         decide paymentHistoryDecision;
#
#         first billingFork then verifyPaymentHistory;
#         first verifyPaymentHistory then paymentHistoryDecision;
#
#         first paymentHistoryDecision;
#             if verifyPaymentHistory.paymentHistoryValid == true then billingVerificationJoin;
#             else joinEnd;
#
#
#         action verifyAccountStatus : Step {
#             ::> description = "Verify the customer's account status.";
#             out accountActive : Boolean;
#         }
#
#         decide accountStatusDecision;
#
#         first billingFork then verifyAccountStatus;
#         first verifyAccountStatus then accountStatusDecision;
#
#         first accountStatusDecision;
#             if verifyAccountStatus.accountActive == true then billingVerificationJoin;
#             else joinEnd;
#
#
#         then join billingVerificationJoin;
#
#         then action prepareBillingResponse : Step {
#             ::> description = "Prepare the billing support response after all required billing checks succeed.";
#         } then joinEnd;
#
#
#         action sendUnsupportedRequestMessage : Step {
#             ::> description = "Inform the customer that the request category is not supported.";
#         } then joinEnd;
#
#
#         then join joinEnd;
#
#         then done;
#     }
# }
# """.strip(),
#     },
#
#     {
#         "input": """
# The workflow starts at the initial node and proceeds to an action named receiveDocumentRequest. This action receives a request to process and publish a document.
#
# After receiveDocumentRequest completes, the workflow executes validateDocument. The validateDocument action checks whether the document is suitable for processing and produces a Boolean output named documentValid.
#
# After validateDocument completes, the workflow reaches a decision node named documentValidationDecision.
#
# If validateDocument.documentValid is false, the workflow executes prepareValidationFailure, which prepares a response indicating that the document could not be processed. This action proceeds to a common final join named joinEnd.
#
# If validateDocument.documentValid is true, the workflow proceeds to a fork node named extractionFork. This fork creates three parallel branches.
#
# In the first parallel branch, the workflow executes extractDocumentText, which extracts the textual content from the document.
#
# In the second parallel branch, the workflow executes extractDocumentMetadata, which extracts metadata such as title and author information.
#
# In the third parallel branch, the workflow executes analyzeDocumentStructure, which analyzes the structure of the document.
#
# Each of the three branches proceeds to a synchronization join named extractionJoin after its corresponding action completes. The workflow waits at extractionJoin until all three extraction and analysis branches have completed.
#
# After extractionJoin, the workflow executes generateContent. This action generates structured content from the extracted information.
#
# The workflow then executes determinePublicationType. This action determines the requested publication destination and produces a String output named publicationType.
#
# After determinePublicationType completes, the workflow reaches a decision node named publicationTypeDecision.
#
# If determinePublicationType.publicationType is equal to "web", the workflow executes prepareWebContent. This action prepares the generated content for web publication.
#
# After prepareWebContent completes, the workflow executes reviewWebContent. This action reviews the prepared web content and produces a Boolean output named approved.
#
# After reviewWebContent, the workflow reaches a decision node named webApprovalDecision. If reviewWebContent.approved is true, the workflow executes publishToWebsite. Otherwise, the workflow executes prepareRejectionMessage.
#
# Both publishToWebsite and prepareRejectionMessage proceed to joinEnd.
#
# If determinePublicationType.publicationType is equal to "email", the workflow executes prepareEmailContent. This action prepares the generated content for email delivery.
#
# After prepareEmailContent completes, the workflow reaches a fork node named emailDeliveryFork. This fork creates two parallel branches.
#
# The first email branch executes sendEmailToRequester, which sends the generated content to the requester.
#
# The second email branch executes archiveEmailContent, which archives the generated email content.
#
# Both email branches proceed to a synchronization join named emailDeliveryJoin. The workflow waits at emailDeliveryJoin until both branches have completed.
#
# After emailDeliveryJoin, the workflow proceeds to joinEnd.
#
# If determinePublicationType.publicationType has any other value, the workflow executes prepareUnsupportedPublicationMessage, which prepares a response indicating that the requested publication type is not supported. This action proceeds to joinEnd.
#
# All failure paths, successful publication paths, rejection paths, and unsupported publication paths converge at joinEnd. After joinEnd, the workflow terminates.
# """.strip(),
#
#         "target": """
# private import MOSAICO::*;
# private import ScalarValues::*;
#
# package DocumentPublicationWorkflow {
#
#     action def ProcessDocumentPublication {
#
#         first start;
#
#         then action receiveDocumentRequest : Step {
#             ::> description = "Receive a request to process and publish a document.";
#         }
#
#         then action validateDocument : Step {
#             ::> description = "Validate whether the received document is suitable for processing.";
#             out documentValid : Boolean;
#         }
#
#         decide documentValidationDecision;
#
#         first validateDocument then documentValidationDecision;
#
#         first documentValidationDecision;
#             if validateDocument.documentValid == true then extractionFork;
#             else prepareValidationFailure;
#
#
#         action prepareValidationFailure : Step {
#             ::> description = "Prepare a response indicating that the document could not be processed.";
#         } then joinEnd;
#
#
#         fork extractionFork;
#
#         first extractionFork then extractDocumentText;
#         first extractionFork then extractDocumentMetadata;
#         first extractionFork then analyzeDocumentStructure;
#
#
#         action extractDocumentText : Step {
#             ::> description = "Extract the textual content from the document.";
#         } then extractionJoin;
#
#
#         action extractDocumentMetadata : Step {
#             ::> description = "Extract metadata such as title and author information from the document.";
#         } then extractionJoin;
#
#
#         action analyzeDocumentStructure : Step {
#             ::> description = "Analyze the structural organization of the document.";
#         } then extractionJoin;
#
#
#         then join extractionJoin;
#
#         then action generateContent : Step {
#             ::> description = "Generate structured content using the extracted document information.";
#         }
#
#         then action determinePublicationType : Step {
#             ::> description = "Determine the requested publication destination.";
#             out publicationType : String;
#         }
#
#         decide publicationTypeDecision;
#
#         first determinePublicationType then publicationTypeDecision;
#
#         first publicationTypeDecision;
#             if determinePublicationType.publicationType == "web" then prepareWebContent;
#             if determinePublicationType.publicationType == "email" then prepareEmailContent;
#             else prepareUnsupportedPublicationMessage;
#
#
#         action prepareWebContent : Step {
#             ::> description = "Prepare the generated content for publication on the website.";
#         }
#
#         then action reviewWebContent : Step {
#             ::> description = "Review the prepared web content before publication.";
#             out approved : Boolean;
#         }
#
#         decide webApprovalDecision;
#
#         first reviewWebContent then webApprovalDecision;
#
#         first webApprovalDecision;
#             if reviewWebContent.approved == true then publishToWebsite;
#             else prepareRejectionMessage;
#
#
#         action publishToWebsite : Step {
#             ::> description = "Publish the approved content to the website.";
#         } then joinEnd;
#
#
#         action prepareRejectionMessage : Step {
#             ::> description = "Prepare a response indicating that the web content was rejected.";
#         } then joinEnd;
#
#
#         action prepareEmailContent : Step {
#             ::> description = "Prepare the generated content for email delivery.";
#         }
#
#         then fork emailDeliveryFork;
#
#
#         action sendEmailToRequester : Step {
#             ::> description = "Send the generated content to the requester by email.";
#         } then emailDeliveryJoin;
#
#
#         action archiveEmailContent : Step {
#             ::> description = "Archive the generated email content.";
#         } then emailDeliveryJoin;
#
#
#         first emailDeliveryFork then sendEmailToRequester;
#         first emailDeliveryFork then archiveEmailContent;
#
#         then join emailDeliveryJoin;
#
#         then joinEnd;
#
#
#         action prepareUnsupportedPublicationMessage : Step {
#             ::> description = "Prepare a response indicating that the requested publication type is not supported.";
#         } then joinEnd;
#
#
#         then join joinEnd;
#
#         then done;
#     }
# }
# """.strip(),
#     },
# ]
FIXED_EXAMPLES = [
    {
        "input": """
Handle a customer support request. Classify the request as technical, billing, or unsupported.

For a technical request, diagnose the issue and determine whether it can be resolved. If it can be resolved, prepare a technical resolution; otherwise, escalate the issue.

For a billing request, retrieve the billing information, then verify the payment history and account status in parallel. If both checks succeed, prepare a billing response. If either check fails, finish through the common final path.

For an unsupported request, inform the customer that the category is not supported.

All terminal branches should converge before the workflow terminates.
""".strip(),

                "target": """
private import MOSAICO::*;
private import ScalarValues::*;

package CustomerSupportWorkflow {

    action def HandleSupportRequest {

        action receiveSupportRequest : Step {
            ::> description = "Receive a customer support request.";
        }

        action classifyRequest : Step {
            ::> description = "Analyze the customer support request and determine its category.";
            out requestType : String;
        }

        action diagnoseTechnicalIssue : Step {
            ::> description = "Analyze the technical problem and determine whether it can be resolved.";
            out resolved : Boolean;
        }

        action prepareTechnicalResolution : Step {
            ::> description = "Prepare a successful response describing the technical resolution.";
        }

        action escalateTechnicalIssue : Step {
            ::> description = "Prepare the unresolved technical issue for escalation to a specialist.";
        }

        action retrieveBillingInformation : Step {
            ::> description = "Retrieve the billing information relevant to the customer request.";
        }

        action verifyPaymentHistory : Step {
            ::> description = "Verify the customer's payment history.";
            out paymentHistoryValid : Boolean;
        }

        action verifyAccountStatus : Step {
            ::> description = "Verify the customer's account status.";
            out accountActive : Boolean;
        }

        action prepareBillingResponse : Step {
            ::> description = "Prepare the billing support response after all required billing checks succeed.";
        }

        action sendUnsupportedRequestMessage : Step {
            ::> description = "Inform the customer that the request category is not supported.";
        }


        decide requestTypeDecision;
        decide technicalResolutionDecision;
        decide paymentHistoryDecision;
        decide accountStatusDecision;

        fork billingFork;

        join billingVerificationJoin;
        join joinEnd;


        first start then receiveSupportRequest;
        first receiveSupportRequest then classifyRequest;
        first classifyRequest then requestTypeDecision;

        first requestTypeDecision;
            if classifyRequest.requestType == "technical" then diagnoseTechnicalIssue;
            if classifyRequest.requestType == "billing" then retrieveBillingInformation;
            else sendUnsupportedRequestMessage;


        first diagnoseTechnicalIssue then technicalResolutionDecision;

        first technicalResolutionDecision;
            if diagnoseTechnicalIssue.resolved == true then prepareTechnicalResolution;
            else escalateTechnicalIssue;

        first prepareTechnicalResolution then joinEnd;
        first escalateTechnicalIssue then joinEnd;


        first retrieveBillingInformation then billingFork;

        first billingFork then verifyPaymentHistory;
        first billingFork then verifyAccountStatus;

        first verifyPaymentHistory then paymentHistoryDecision;

        first paymentHistoryDecision;
            if verifyPaymentHistory.paymentHistoryValid == true then billingVerificationJoin;
            else joinEnd;

        first verifyAccountStatus then accountStatusDecision;

        first accountStatusDecision;
            if verifyAccountStatus.accountActive == true then billingVerificationJoin;
            else joinEnd;

        first billingVerificationJoin then prepareBillingResponse;
        first prepareBillingResponse then joinEnd;

        first sendUnsupportedRequestMessage then joinEnd;

        first joinEnd then done;
    }
}
""".strip(),
    },

    {
        "input": """
Process and publish a document.

First validate the document. If it is invalid, prepare a validation-failure response.

If it is valid, extract the document text, metadata, and structure in parallel. After these operations complete, generate structured content and determine whether the requested publication destination is web, email, or unsupported.

For web publication, prepare the web content, review it, and publish it only if it is approved. Otherwise prepare a rejection response.

For email publication, prepare the email content, then send it to the requester and archive it in parallel.

For an unsupported publication type, prepare an unsupported-publication response.

All terminal paths should converge before termination.
""".strip(),

        "target": """
        private import MOSAICO::*;
        private import ScalarValues::*;

        package DocumentPublicationWorkflow {

            action def ProcessDocumentPublication {

                action receiveDocumentRequest : Step {
                    ::> description = "Receive a request to process and publish a document.";
                }

                action validateDocument : Step {
                    ::> description = "Validate whether the received document is suitable for processing.";
                    out documentValid : Boolean;
                }

                action prepareValidationFailure : Step {
                    ::> description = "Prepare a response indicating that the document could not be processed.";
                }

                action extractDocumentText : Step {
                    ::> description = "Extract the textual content from the document.";
                }

                action extractDocumentMetadata : Step {
                    ::> description = "Extract metadata such as title and author information from the document.";
                }

                action analyzeDocumentStructure : Step {
                    ::> description = "Analyze the structural organization of the document.";
                }

                action generateContent : Step {
                    ::> description = "Generate structured content using the extracted document information.";
                }

                action determinePublicationType : Step {
                    ::> description = "Determine the requested publication destination.";
                    out publicationType : String;
                }

                action prepareWebContent : Step {
                    ::> description = "Prepare the generated content for publication on the website.";
                }

                action reviewWebContent : Step {
                    ::> description = "Review the prepared web content before publication.";
                    out approved : Boolean;
                }

                action publishToWebsite : Step {
                    ::> description = "Publish the approved content to the website.";
                }

                action prepareRejectionMessage : Step {
                    ::> description = "Prepare a response indicating that the web content was rejected.";
                }

                action prepareEmailContent : Step {
                    ::> description = "Prepare the generated content for email delivery.";
                }

                action sendEmailToRequester : Step {
                    ::> description = "Send the generated content to the requester by email.";
                }

                action archiveEmailContent : Step {
                    ::> description = "Archive the generated email content.";
                }

                action prepareUnsupportedPublicationMessage : Step {
                    ::> description = "Prepare a response indicating that the requested publication type is not supported.";
                }


                decide documentValidationDecision;
                decide publicationTypeDecision;
                decide webApprovalDecision;

                fork extractionFork;
                fork emailDeliveryFork;

                join extractionJoin;
                join emailDeliveryJoin;
                join joinEnd;


                first start then receiveDocumentRequest;
                first receiveDocumentRequest then validateDocument;
                first validateDocument then documentValidationDecision;

                first documentValidationDecision;
                    if validateDocument.documentValid == true then extractionFork;
                    else prepareValidationFailure;

                first prepareValidationFailure then joinEnd;


                first extractionFork then extractDocumentText;
                first extractionFork then extractDocumentMetadata;
                first extractionFork then analyzeDocumentStructure;

                first extractDocumentText then extractionJoin;
                first extractDocumentMetadata then extractionJoin;
                first analyzeDocumentStructure then extractionJoin;

                first extractionJoin then generateContent;
                first generateContent then determinePublicationType;
                first determinePublicationType then publicationTypeDecision;

                first publicationTypeDecision;
                    if determinePublicationType.publicationType == "web" then prepareWebContent;
                    if determinePublicationType.publicationType == "email" then prepareEmailContent;
                    else prepareUnsupportedPublicationMessage;


                first prepareWebContent then reviewWebContent;
                first reviewWebContent then webApprovalDecision;

                first webApprovalDecision;
                    if reviewWebContent.approved == true then publishToWebsite;
                    else prepareRejectionMessage;

                first publishToWebsite then joinEnd;
                first prepareRejectionMessage then joinEnd;


                first prepareEmailContent then emailDeliveryFork;

                first emailDeliveryFork then sendEmailToRequester;
                first emailDeliveryFork then archiveEmailContent;

                first sendEmailToRequester then emailDeliveryJoin;
                first archiveEmailContent then emailDeliveryJoin;

                first emailDeliveryJoin then joinEnd;


                first prepareUnsupportedPublicationMessage then joinEnd;

                first joinEnd then done;
            }
        }
""".strip(),
    },
]


def format_examples(examples, start_index=1):
    formatted = []

    for i, ex in enumerate(examples, start=start_index):
        formatted.append(
            f"""Example {i}
User prompt:
{ex["input"]}

SysML v2:
{ex["target"]}
"""
        )

    return "\n\n".join(formatted)

def build_rag_prompt(
    user_input: str,
    retrieved_examples: List[Dict[str, str]]
) -> str:

    fixed_examples_block = format_examples(
        FIXED_EXAMPLES,
        start_index=1
    )

    return f"""
You are an expert in SysML v2 workflow modeling.

Translate the natural-language user request into a syntactically valid SysML v2 workflow.

The examples below demonstrate the exact SysML v2 syntax and modeling conventions to follow.

{fixed_examples_block}

Important instructions:

WORKFLOW FIDELITY
- Treat the user request as the authoritative specification.
- Preserve every action, ordering constraint, decision, branch, parallel behavior, loop, and termination behavior explicitly stated or directly required by the request.
- Do not invent unnecessary workflow behavior.
- When the user request leaves implementation-level SysML details unspecified, introduce only the minimal modeling elements necessary to represent the requested workflow.

SYSML STRUCTURE
- Inside the action def, declare all actions first.
- Then declare all decide, fork, and join nodes.
- Only after all declarations are complete, define the control flow.
- Once the first control-flow statement appears, do not declare any additional action, decide, fork, or join.
- Never use then action, then fork, or then join.
- Never append a succession to an action declaration.
- Every normal control-flow edge must be:
  first <source> then <target>;
- Every termination must be:
  first <source> then done;

DECISIONS
- Declare each decision separately using:
  decide <decisionName>;
- Connect the action that produces the value needed by the decision using:
  first <producingAction> then <decisionName>;
- Then define the branches using:
  first <decisionName>;
      if <BooleanExpression> then <declaredNode>;
      else <declaredNode>;
- Every branch target must already be declared.
- Never declare an action inside an if or else branch.
- After then in an if/else branch, write only the target node name followed by a semicolon.
- For a decision with more than two alternatives, use multiple if branches followed by an optional final else.
- Never use else if.

OUTPUTS USED BY DECISIONS
- Every value referenced in a decision guard must be explicitly declared as a typed output of the action that produces it.
- If the user explicitly specifies an output name or type, preserve it.
- If the user describes a decision but does not specify an output variable, introduce the minimal typed output needed to represent that decision.
- Use clear output names that reflect the meaning of the decision, such as approved, valid, authorized, messageType, or result.
- Boolean: out <name> : Boolean;
- String: out <name> : String;
- Integer: out <name> : Integer;
- Real: out <name> : Real;
- Always reference an action output as:
  <actionName>.<outputName>
- Never reference an undeclared output or a bare variable.
- The output referenced by a guard must exist in the producing action declaration.

DECISION CONDITIONS
- Every guard must evaluate to a Boolean expression.
- Boolean example:
  if authenticateUser.success == true then processRequest;
- String example:
  if determineMessageType.messageType == "audio" then processAudioMessage;

SCALAR TYPES
- If Boolean, String, Integer, Real, or another ScalarValues type is used, include:
  private import ScalarValues::*;

EXAMPLES
- Follow the SysML syntax and structural organization demonstrated by the examples.
- The examples show how a concise user request can be expanded into the minimal SysML structure necessary to represent it.
- Do not copy workflow behavior that is absent from the new user request.

OUTPUT FORMAT
- Output only SysML v2 code.
- Do not add explanations or markdown fences.

Before answering, verify:
1. All actions and control nodes are declared before the first control-flow statement.
2. No declaration appears inside the control-flow section.
3. Every normal edge is first <source> then <target>;
4. Every decision follows the declared decision pattern above.
5. Every decision target is already declared.
6. Every guard output exists in its producing action and has an explicit type.
7. Every guard references the output as <action>.<output>.
8. There are no undeclared variables in decision guards.
9. No else if is used.
10. Every termination is first <source> then done;

User request:
{user_input}
""".strip()
# The following examples were retrieved because they may contain structures or workflow patterns relevant to the new workflow.
#
# {retrieved_examples_block}

# - Never generate a standalone succession such as: then done;

    # ACTION DECLARATIONS
    # - Declare all actions before defining control-flow relations.
    # - Never declare an action inside a succession, decision branch, or fork branch.
    # - Never declare a new Step directly after then.
    # - Define each action separately first, then reference only its declared name in the control flow.
    #
    # CONTROL-FLOW SUCCESSION
    # - Every action, decision, fork, and join must be declared separately from the control flow.
    # - Every control-flow relation must use exactly: first <source> then <target>;
    # - Never use a standalone `then <target>;`.
    # - Never append `then <target>` after an action declaration.
    # - Never chain multiple targets such as: first A then B then C;
    # - Never write: action A { ... } then B;
    # - Never write: then action ..., then fork ..., or then join ...
    # - Instead, declare the nodes separately and connect them using separate `first <source> then <target>;` statements.
    # - Termination must use: first <source> then done;
    #
    # OUTPUTS AND DECISION VARIABLES
    # - Every value referenced in a decision guard must be explicitly declared as an output of an action.
    # - Never reference an undeclared variable.
    # - When a value comes from an action output, reference it as: <actionName>.<outputName>
    # - Every action output must have an explicit type.
    # - Boolean outputs must use: out <name> : Boolean;
    # - String outputs must use: out <name> : String;
    # - Integer outputs must use: out <name> : Integer;
    # - Real outputs must use: out <name> : Real;
    #
    # DECISION BRANCHES
    # - Every action used as a decision target must have a separate action declaration.
    # - Inside an if/else branch, reference only the declared node name:
    #   if <BooleanExpression> then <declaredNode>;
    #   else <declaredNode>;
    # - Never declare an action inside an if/else branch and never put : Step or an action body after then.