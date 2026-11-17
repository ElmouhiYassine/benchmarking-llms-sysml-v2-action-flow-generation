private import MOSAICO::*;
private import ScalarValues::*;

package SequentialWorkflow {
    action def ProcessRequest {
        solutionAgent : SolutionAgent;

        action receiveRequest : Step {
            agent = solutionAgent;
        }
        action validateRequest : Step {
            out attribute isValid : Boolean;
            agent = solutionAgent;
        }
        action rejectRequest : Step {
            agent = solutionAgent;
        }
        action processPayment : Step {
            agent = solutionAgent;
        }
        action arrangeShipment : Step {
            agent = solutionAgent;
        }
        action notifyCustomer : Step {
            agent = solutionAgent;
        }

        first start then receiveRequest;
        first receiveRequest then validateRequest;

        decide validityDecision;
        first validateRequest then validityDecision;
        first validityDecision;
            if validateRequest.isValid then processPayment;
            else rejectRequest;

        first rejectRequest then done;

        first processPayment then arrangeShipment;
        first arrangeShipment then notifyCustomer;
        first notifyCustomer then done;
    }
}
