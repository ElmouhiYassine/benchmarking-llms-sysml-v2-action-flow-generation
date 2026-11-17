private import MOSAICO::*;
private import ScalarValues::*;

package ReversedWorkflow {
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

        first start then notifyCustomer;
        first notifyCustomer then parallelFork;

        fork parallelFork;
        first parallelFork then processPayment;
        first parallelFork then arrangeShipment;

        join parallelJoin;
        first processPayment then parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then validateRequest;
        first validateRequest then receiveRequest;

        decide validityDecision;
        first receiveRequest then validityDecision;
        first validityDecision;
            if validateRequest.isValid then done;
            else rejectRequest;

        first rejectRequest then done;
    }
}
