private import MOSAICO::*;
private import ScalarValues::*;

package ExtraDecisionWorkflow {
    action def ProcessRequest {
        solutionAgent : SolutionAgent;

        action collectRequest : Step {
            agent = solutionAgent;
        }
        action verifyRequest : Step {
            out attribute isValid : Boolean;
            agent = solutionAgent;
        }
        action rejectRequest : Step {
            agent = solutionAgent;
        }
        action handlePayment : Step {
            agent = solutionAgent;
        }
        action scheduleShipment : Step {
            agent = solutionAgent;
        }
        action notifyCustomer : Step {
            agent = solutionAgent;
        }

        first start then collectRequest;
        first collectRequest then verifyRequest;

        decide validityDecision;
        first verifyRequest then validityDecision;
        first validityDecision;
            if verifyRequest.isValid then parallelFork;
            else rejectRequest;
        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then handlePayment;
        first parallelFork then scheduleShipment;

        join parallelJoin;
        first handlePayment then parallelJoin;
        first scheduleShipment then parallelJoin;

        decide notificationDecision;
        first parallelJoin then notificationDecision;
        first notificationDecision;
            if verifyRequest.isValid then notifyCustomer;
            else done;
        first notifyCustomer then done;
    }
}
